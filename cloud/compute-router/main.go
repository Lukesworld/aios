// Compute router prototype: consent-based scheduling across browser/PWA,
// edge (Cloudflare Worker dispatch) and Oracle/server agent nodes.
// Zero spend is a hard gate: any job with budget != 0 is rejected, and only
// explicitly consented, unexpired, unrevoked nodes ever receive work.
// Every consent, assignment and verified result is written to an
// Ed25519-signed, hash-chained ledger.
package main

import (
	"bytes"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"math"
	"net/http"
	"os"
	"sort"
	"sync"
	"time"
)

// ---------- types ----------

type NodeKind string

const (
	KindBrowser NodeKind = "browser"
	KindPWA     NodeKind = "pwa"
	KindEdge    NodeKind = "edge"
	KindOracle  NodeKind = "oracle"
)

type Consent struct {
	Granted       bool      `json:"granted"`        // must be true; no consent, no work, ever
	ExpiresAt     time.Time `json:"expires_at"`     // consent is time-boxed
	MaxJobSeconds int       `json:"max_job_seconds"`
	MaxConcurrent int       `json:"max_concurrent"`
	AllowedJobs   []string  `json:"allowed_jobs"`   // e.g. ["primes","hashchain"]
	ChargingOnly  bool      `json:"charging_only"`
	IdleOnly      bool      `json:"idle_only"`
	MaxCPUPct     int       `json:"max_cpu_pct"`    // advisory cap honoured by client/agent
}

type Node struct {
	ID        string    `json:"id"`
	Kind      NodeKind  `json:"kind"`
	Endpoint  string    `json:"endpoint,omitempty"` // edge dispatch URL
	Consent   Consent   `json:"consent"`
	TokenHash string    `json:"-"`
	Charging  bool      `json:"charging"`
	Idle      bool      `json:"idle"`
	Load      float64   `json:"load"` // 0..1 self-reported
	LastSeen  time.Time `json:"last_seen"`
	Revoked   bool      `json:"revoked"`
	Strikes   int       `json:"strikes"`
	Running   int       `json:"running"`
}

type Job struct {
	ID          string `json:"id"`
	Type        string `json:"type"` // primes | hashchain
	Seed        string `json:"seed,omitempty"`
	Lo          int64  `json:"lo,omitempty"`
	Hi          int64  `json:"hi,omitempty"`
	Iterations  int64  `json:"iterations,omitempty"`
	Shards      int    `json:"shards"`
	BudgetCents int    `json:"budget_cents"` // must be 0 — zero-spend hard gate
	Status      string `json:"status"`       // pending|running|complete|failed
	CreatedAt   time.Time `json:"created_at"`
}

type Shard struct {
	JobID  string `json:"job_id"`
	Index  int    `json:"index"`
	Type   string `json:"type"`
	Seed   string `json:"seed,omitempty"`
	Lo     int64  `json:"lo,omitempty"`
	Hi     int64  `json:"hi,omitempty"`
	Iter   int64  `json:"iterations,omitempty"`
}

type Assignment struct {
	ID       string    `json:"id"`
	Shard    Shard     `json:"shard"`
	NodeID   string    `json:"node_id"`
	Status   string    `json:"status"` // assigned|verified|rejected|cancelled
	Result   string    `json:"result,omitempty"`
	Assigned time.Time `json:"assigned_at"`
}

// ---------- ledger (signed hash chain, same pattern as aios-cloud) ----------

type ledgerRecord struct {
	Prev string          `json:"prev"`
	At   time.Time       `json:"at"`
	Kind string          `json:"kind"`
	Data json.RawMessage `json:"data"`
}
type ledgerEntry struct {
	ledgerRecord
	Hash      string `json:"hash"`
	Signature []byte `json:"signature"`
}

func (r ledgerRecord) digest() []byte {
	b, _ := json.Marshal(r)
	h := sha256.Sum256(b)
	return h[:]
}

// ---------- router ----------

type Router struct {
	mu          sync.Mutex
	key         ed25519.PrivateKey
	nodes       map[string]*Node
	jobs        map[string]*Job
	assignments map[string]*Assignment
	ledger      []ledgerEntry
	client      *http.Client
	now         func() time.Time
}

func NewRouter() *Router {
	_, key, _ := ed25519.GenerateKey(rand.Reader)
	return &Router{key: key, nodes: map[string]*Node{}, jobs: map[string]*Job{},
		assignments: map[string]*Assignment{}, client: &http.Client{Timeout: 10 * time.Second},
		now: time.Now}
}

func randID(prefix string) string {
	b := make([]byte, 8)
	rand.Read(b)
	return prefix + hex.EncodeToString(b)
}

func (r *Router) logEvent(kind string, data any) {
	raw, _ := json.Marshal(data)
	prev := ""
	if n := len(r.ledger); n > 0 {
		prev = r.ledger[n-1].Hash
	}
	rec := ledgerRecord{Prev: prev, At: r.now().UTC(), Kind: kind, Data: raw}
	h := rec.digest()
	r.ledger = append(r.ledger, ledgerEntry{rec, hex.EncodeToString(h), ed25519.Sign(r.key, h)})
}

func (r *Router) VerifyLedger() (bool, int, string) {
	pub := r.key.Public().(ed25519.PublicKey)
	prev := ""
	for i, e := range r.ledger {
		h := e.ledgerRecord.digest()
		if e.Prev != prev || e.Hash != hex.EncodeToString(h) || !ed25519.Verify(pub, h, e.Signature) {
			return false, i, prev
		}
		prev = e.Hash
	}
	return true, len(r.ledger), prev
}

// ---------- deterministic work (identical in Go agent + browser JS) ----------

func runShard(s Shard) string {
	switch s.Type {
	case "primes": // count primes in [lo,hi)
		var count int64
		for n := s.Lo; n < s.Hi; n++ {
			if isPrime(n) {
				count++
			}
		}
		return fmt.Sprintf("%d", count)
	case "hashchain": // iterated SHA-256 over seed bytes
		h := sha256.Sum256([]byte(s.Seed))
		for i := int64(1); i < s.Iter; i++ {
			h = sha256.Sum256(h[:])
		}
		return hex.EncodeToString(h[:])
	}
	return ""
}

func isPrime(n int64) bool {
	if n < 2 {
		return false
	}
	for d := int64(2); d <= int64(math.Sqrt(float64(n))); d++ {
		if n%d == 0 {
			return false
		}
	}
	return true
}

func shardJob(j *Job) []Shard {
	shards := make([]Shard, j.Shards)
	for i := 0; i < j.Shards; i++ {
		s := Shard{JobID: j.ID, Index: i, Type: j.Type}
		if j.Type == "primes" {
			span := (j.Hi - j.Lo) / int64(j.Shards)
			s.Lo = j.Lo + span*int64(i)
			s.Hi = s.Lo + span
			if i == j.Shards-1 {
				s.Hi = j.Hi
			}
		} else {
			s.Seed = fmt.Sprintf("%s/%d", j.Seed, i)
			s.Iter = j.Iterations
		}
		shards[i] = s
	}
	return shards
}

// ---------- scheduling ----------

// eligible is the consent gate. Every condition must hold; there is no
// path to assignment that skips it.
func (r *Router) eligible(n *Node, jobType string) bool {
	c := n.Consent
	if !c.Granted || n.Revoked || r.now().After(c.ExpiresAt) {
		return false
	}
	if r.now().Sub(n.LastSeen) > 90*time.Second {
		return false // stale heartbeat
	}
	if c.ChargingOnly && !n.Charging {
		return false
	}
	if c.IdleOnly && !n.Idle {
		return false
	}
	if n.Running >= max(1, c.MaxConcurrent) || n.Strikes >= 3 {
		return false
	}
	for _, t := range c.AllowedJobs {
		if t == jobType {
			return true
		}
	}
	return false
}

func kindRank(k NodeKind) int { // long/server work prefers oracle, then edge, then devices
	switch k {
	case KindOracle:
		return 0
	case KindEdge:
		return 1
	case KindPWA:
		return 2
	default:
		return 3
	}
}

// schedule assigns every unassigned shard of a job to the best eligible
// node. Edge nodes are dispatched by HTTP POST; others poll.
func (r *Router) schedule(j *Job) {
	assigned := map[int]bool{}
	for _, a := range r.assignments {
		if a.Shard.JobID == j.ID && (a.Status == "assigned" || a.Status == "verified") {
			assigned[a.Shard.Index] = true
		}
	}
	for _, s := range shardJob(j) {
		if assigned[s.Index] {
			continue
		}
		var cands []*Node
		for _, n := range r.nodes {
			if r.eligible(n, j.Type) {
				cands = append(cands, n)
			}
		}
		if len(cands) == 0 {
			return // stays pending; never forced onto a non-consenting node
		}
		sort.Slice(cands, func(a, b int) bool {
			if kindRank(cands[a].Kind) != kindRank(cands[b].Kind) {
				return kindRank(cands[a].Kind) < kindRank(cands[b].Kind)
			}
			return cands[a].Load < cands[b].Load
		})
		n := cands[0]
		a := &Assignment{ID: randID("asg-"), Shard: s, NodeID: n.ID, Status: "assigned", Assigned: r.now()}
		r.assignments[a.ID] = a
		n.Running++
		j.Status = "running"
		r.logEvent("shard_assigned", map[string]any{"assignment": a.ID, "job": j.ID, "shard": s.Index, "node": n.ID, "kind": n.Kind})
		if n.Kind == KindEdge && n.Endpoint != "" {
			go r.dispatchEdge(n, a)
		}
	}
}

func (r *Router) dispatchEdge(n *Node, a *Assignment) {
	body, _ := json.Marshal(a)
	resp, err := r.client.Post(n.Endpoint, "application/json", bytes.NewReader(body))
	if err != nil {
		return
	}
	defer resp.Body.Close()
	var out struct{ Result string `json:"result"` }
	if json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&out) == nil && out.Result != "" {
		r.submitResult(a.ID, out.Result)
	}
}

// submitResult verifies by deterministic recompute before accepting.
// A wrong result is rejected, struck, and the shard rescheduled.
func (r *Router) submitResult(id, result string) bool {
	r.mu.Lock()
	defer r.mu.Unlock()
	a := r.assignments[id]
	if a == nil || a.Status != "assigned" {
		return false
	}
	n := r.nodes[a.NodeID]
	if n != nil && n.Running > 0 {
		n.Running--
	}
	if result != runShard(a.Shard) {
		a.Status = "rejected"
		if n != nil {
			n.Strikes++
		}
		r.logEvent("shard_rejected", map[string]any{"assignment": id, "node": a.NodeID})
		if j := r.jobs[a.Shard.JobID]; j != nil {
			r.schedule(j)
		}
		return false
	}
	a.Status, a.Result = "verified", result
	r.logEvent("shard_verified", map[string]any{"assignment": id, "job": a.Shard.JobID, "shard": a.Shard.Index, "node": a.NodeID, "result": result})
	if j := r.jobs[a.Shard.JobID]; j != nil {
		done := 0
		for _, x := range r.assignments {
			if x.Shard.JobID == j.ID && x.Status == "verified" {
				done++
			}
		}
		if done == j.Shards {
			j.Status = "complete"
			r.logEvent("job_completed", map[string]any{"job": j.ID, "shards": done})
		} else {
			r.schedule(j) // a concurrency slot freed; assign next shard
		}
	}
	return true
}

// ---------- HTTP API ----------

func reply(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(v)
}
func decode(r *http.Request, v any) bool {
	return json.NewDecoder(io.LimitReader(r.Body, 1<<20)).Decode(v) == nil
}

func (r *Router) authNode(req *http.Request, id string) *Node {
	n := r.nodes[id]
	if n == nil {
		return nil
	}
	h := sha256.Sum256([]byte(req.Header.Get("X-Node-Token")))
	if hex.EncodeToString(h[:]) != n.TokenHash {
		return nil
	}
	return n
}

func (r *Router) Handler() http.Handler {
	mux := http.NewServeMux()

	mux.HandleFunc("POST /api/nodes", func(w http.ResponseWriter, req *http.Request) {
		var in struct {
			Kind     NodeKind `json:"kind"`
			Endpoint string   `json:"endpoint"`
			Consent  Consent  `json:"consent"`
		}
		if !decode(req, &in) {
			reply(w, 400, map[string]string{"error": "bad json"})
			return
		}
		if !in.Consent.Granted {
			reply(w, 403, map[string]string{"error": "explicit consent required; no consent, no work"})
			return
		}
		if in.Consent.ExpiresAt.IsZero() || r.now().After(in.Consent.ExpiresAt) {
			reply(w, 400, map[string]string{"error": "consent must be time-boxed with a future expiry"})
			return
		}
		switch in.Kind {
		case KindBrowser, KindPWA, KindEdge, KindOracle:
		default:
			reply(w, 400, map[string]string{"error": "kind must be browser|pwa|edge|oracle"})
			return
		}
		token := randID("tok-")
		th := sha256.Sum256([]byte(token))
		n := &Node{ID: randID("node-"), Kind: in.Kind, Endpoint: in.Endpoint, Consent: in.Consent,
			TokenHash: hex.EncodeToString(th[:]), Idle: true, LastSeen: r.now()}
		r.mu.Lock()
		r.nodes[n.ID] = n
		consentJSON, _ := json.Marshal(in.Consent)
		ch := sha256.Sum256(consentJSON)
		r.logEvent("node_registered", map[string]any{"node": n.ID, "kind": n.Kind, "consent_sha256": hex.EncodeToString(ch[:]), "expires_at": in.Consent.ExpiresAt})
		for _, j := range r.jobs {
			if j.Status == "pending" || j.Status == "running" {
				r.schedule(j)
			}
		}
		r.mu.Unlock()
		reply(w, 201, map[string]string{"node_id": n.ID, "token": token})
	})

	mux.HandleFunc("POST /api/nodes/{id}/heartbeat", func(w http.ResponseWriter, req *http.Request) {
		var in struct {
			Charging bool    `json:"charging"`
			Idle     bool    `json:"idle"`
			Load     float64 `json:"load"`
		}
		decode(req, &in)
		r.mu.Lock()
		defer r.mu.Unlock()
		n := r.authNode(req, req.PathValue("id"))
		if n == nil {
			reply(w, 401, map[string]string{"error": "bad node token"})
			return
		}
		n.Charging, n.Idle, n.Load, n.LastSeen = in.Charging, in.Idle, in.Load, r.now()
		reply(w, 200, map[string]bool{"ok": true})
	})

	// Revoke: instant, unconditional. Pending assignments are cancelled.
	mux.HandleFunc("POST /api/nodes/{id}/revoke", func(w http.ResponseWriter, req *http.Request) {
		r.mu.Lock()
		defer r.mu.Unlock()
		n := r.authNode(req, req.PathValue("id"))
		if n == nil {
			reply(w, 401, map[string]string{"error": "bad node token"})
			return
		}
		n.Revoked, n.Consent.Granted = true, false
		for _, a := range r.assignments {
			if a.NodeID == n.ID && a.Status == "assigned" {
				a.Status = "cancelled"
				if n.Running > 0 {
					n.Running--
				}
			}
		}
		r.logEvent("consent_revoked", map[string]any{"node": n.ID})
		reply(w, 200, map[string]bool{"revoked": true})
	})

	mux.HandleFunc("GET /api/nodes/{id}/next", func(w http.ResponseWriter, req *http.Request) {
		r.mu.Lock()
		defer r.mu.Unlock()
		n := r.authNode(req, req.PathValue("id"))
		if n == nil {
			reply(w, 401, map[string]string{"error": "bad node token"})
			return
		}
		n.LastSeen = r.now()
		for _, a := range r.assignments {
			if a.NodeID == n.ID && a.Status == "assigned" {
				reply(w, 200, a)
				return
			}
		}
		reply(w, 204, nil)
	})

	mux.HandleFunc("POST /api/assignments/{id}/result", func(w http.ResponseWriter, req *http.Request) {
		var in struct{ Result string `json:"result"` }
		if !decode(req, &in) {
			reply(w, 400, map[string]string{"error": "bad json"})
			return
		}
		if r.submitResult(req.PathValue("id"), in.Result) {
			reply(w, 200, map[string]bool{"verified": true})
		} else {
			reply(w, 409, map[string]bool{"verified": false})
		}
	})

	mux.HandleFunc("POST /api/jobs", func(w http.ResponseWriter, req *http.Request) {
		var j Job
		if !decode(req, &j) {
			reply(w, 400, map[string]string{"error": "bad json"})
			return
		}
		if j.BudgetCents != 0 {
			reply(w, 400, map[string]string{"error": "zero-spend router: budget_cents must be 0"})
			return
		}
		if j.Type != "primes" && j.Type != "hashchain" {
			reply(w, 400, map[string]string{"error": "type must be primes|hashchain"})
			return
		}
		if j.Shards < 1 {
			j.Shards = 1
		}
		j.ID, j.Status, j.CreatedAt = randID("job-"), "pending", r.now()
		r.mu.Lock()
		r.jobs[j.ID] = &j
		r.logEvent("job_submitted", map[string]any{"job": j.ID, "type": j.Type, "shards": j.Shards, "budget_cents": 0})
		r.schedule(&j)
		r.mu.Unlock()
		reply(w, 201, j)
	})

	mux.HandleFunc("GET /api/jobs/{id}", func(w http.ResponseWriter, req *http.Request) {
		r.mu.Lock()
		defer r.mu.Unlock()
		j := r.jobs[req.PathValue("id")]
		if j == nil {
			reply(w, 404, map[string]string{"error": "no job"})
			return
		}
		results := map[int]string{}
		for _, a := range r.assignments {
			if a.Shard.JobID == j.ID && a.Status == "verified" {
				results[a.Shard.Index] = a.Result
			}
		}
		reply(w, 200, map[string]any{"job": j, "results": results})
	})

	mux.HandleFunc("GET /api/ledger/verify", func(w http.ResponseWriter, req *http.Request) {
		r.mu.Lock()
		defer r.mu.Unlock()
		ok, count, head := r.VerifyLedger()
		reply(w, 200, map[string]any{"valid": ok, "entries": count, "head": head,
			"public_key": hex.EncodeToString(r.key.Public().(ed25519.PublicKey))})
	})
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, req *http.Request) {
		reply(w, 200, map[string]string{"status": "ok"})
	})
	return mux
}

// ---------- agent mode (Oracle/server node; same protocol as browser) ----------

func runAgent(routerURL, kind string, consent Consent) error {
	body, _ := json.Marshal(map[string]any{"kind": kind, "consent": consent})
	resp, err := http.Post(routerURL+"/api/nodes", "application/json", bytes.NewReader(body))
	if err != nil {
		return err
	}
	var reg struct {
		NodeID string `json:"node_id"`
		Token  string `json:"token"`
	}
	json.NewDecoder(resp.Body).Decode(&reg)
	resp.Body.Close()
	if reg.NodeID == "" {
		return fmt.Errorf("registration refused")
	}
	log.Printf("agent registered %s kind=%s consent_expires=%s", reg.NodeID, kind, consent.ExpiresAt)
	for time.Now().Before(consent.ExpiresAt) {
		req, _ := http.NewRequest("GET", routerURL+"/api/nodes/"+reg.NodeID+"/next", nil)
		req.Header.Set("X-Node-Token", reg.Token)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			time.Sleep(2 * time.Second)
			continue
		}
		if resp.StatusCode == 204 {
			resp.Body.Close()
			time.Sleep(time.Second)
			continue
		}
		var a Assignment
		json.NewDecoder(resp.Body).Decode(&a)
		resp.Body.Close()
		result := runShard(a.Shard)
		rb, _ := json.Marshal(map[string]string{"result": result})
		http.Post(routerURL+"/api/assignments/"+a.ID+"/result", "application/json", bytes.NewReader(rb))
		log.Printf("shard %s/%d done", a.Shard.JobID, a.Shard.Index)
	}
	log.Printf("consent expired; agent stopping (no consent, no work)")
	return nil
}

func main() {
	mode := flag.String("mode", "router", "router|agent")
	addr := flag.String("addr", "127.0.0.1:8091", "router listen address")
	routerURL := flag.String("router", "http://127.0.0.1:8091", "router URL (agent)")
	kind := flag.String("kind", "oracle", "agent node kind")
	consentMins := flag.Int("consent-minutes", 60, "agent consent duration (explicit, time-boxed)")
	flag.Parse()
	if *mode == "agent" {
		consent := Consent{Granted: true, ExpiresAt: time.Now().Add(time.Duration(*consentMins) * time.Minute),
			MaxJobSeconds: 300, MaxConcurrent: 2, AllowedJobs: []string{"primes", "hashchain"}, MaxCPUPct: 50}
		log.Fatal(runAgent(*routerURL, *kind, consent))
	}
	r := NewRouter()
	log.Printf("compute router on %s (zero-spend, consent-gated)", *addr)
	log.Fatal(http.ListenAndServe(*addr, r.Handler()))
}

var _ = os.Getenv
