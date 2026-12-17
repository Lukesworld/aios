package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func consent() Consent {
	return Consent{Granted: true, ExpiresAt: time.Now().Add(time.Hour), MaxJobSeconds: 60,
		MaxConcurrent: 2, AllowedJobs: []string{"primes", "hashchain"}, MaxCPUPct: 25}
}

func post(t *testing.T, url string, v any) (*http.Response, map[string]any) {
	t.Helper()
	b, _ := json.Marshal(v)
	resp, err := http.Post(url, "application/json", bytes.NewReader(b))
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	var out map[string]any
	json.NewDecoder(resp.Body).Decode(&out)
	return resp, out
}

func register(t *testing.T, base, kind string, c Consent) (string, string) {
	t.Helper()
	resp, out := post(t, base+"/api/nodes", map[string]any{"kind": kind, "consent": c})
	if resp.StatusCode != 201 {
		t.Fatalf("register %s: %d %v", kind, resp.StatusCode, out)
	}
	return out["node_id"].(string), out["token"].(string)
}

func TestNoConsentNoWork(t *testing.T) {
	srv := httptest.NewServer(NewRouter().Handler())
	defer srv.Close()
	c := consent()
	c.Granted = false
	resp, _ := post(t, srv.URL+"/api/nodes", map[string]any{"kind": "browser", "consent": c})
	if resp.StatusCode != 403 {
		t.Fatalf("unconsented registration: got %d want 403", resp.StatusCode)
	}
	// job with no consented nodes stays pending, never forced
	_, job := post(t, srv.URL+"/api/jobs", Job{Type: "primes", Lo: 0, Hi: 1000, Shards: 2})
	if job["status"] != "pending" {
		t.Fatalf("job without nodes: %v", job)
	}
}

func TestZeroSpendGate(t *testing.T) {
	srv := httptest.NewServer(NewRouter().Handler())
	defer srv.Close()
	resp, _ := post(t, srv.URL+"/api/jobs", Job{Type: "primes", Hi: 100, Shards: 1, BudgetCents: 1})
	if resp.StatusCode != 400 {
		t.Fatalf("paid job: got %d want 400", resp.StatusCode)
	}
}

func TestEndToEndVerifiedAndLedger(t *testing.T) {
	r := NewRouter()
	srv := httptest.NewServer(r.Handler())
	defer srv.Close()
	id, token := register(t, srv.URL, "oracle", consent())
	_, job := post(t, srv.URL+"/api/jobs", Job{Type: "primes", Lo: 0, Hi: 10000, Shards: 4})
	jobID := job["id"].(string)
	// agent loop: poll, compute, submit
	for i := 0; i < 4; i++ {
		req, _ := http.NewRequest("GET", srv.URL+"/api/nodes/"+id+"/next", nil)
		req.Header.Set("X-Node-Token", token)
		resp, err := http.DefaultClient.Do(req)
		if err != nil || resp.StatusCode != 200 {
			t.Fatalf("next: %v %d", err, resp.StatusCode)
		}
		var a Assignment
		json.NewDecoder(resp.Body).Decode(&a)
		resp.Body.Close()
		resp2, out := post(t, srv.URL+"/api/assignments/"+a.ID+"/result", map[string]string{"result": runShard(a.Shard)})
		if resp2.StatusCode != 200 || out["verified"] != true {
			t.Fatalf("result: %d %v", resp2.StatusCode, out)
		}
	}
	resp, _ := http.Get(srv.URL + "/api/jobs/" + jobID)
	var got struct {
		Job     Job            `json:"job"`
		Results map[int]string `json:"results"`
	}
	json.NewDecoder(resp.Body).Decode(&got)
	resp.Body.Close()
	if got.Job.Status != "complete" || len(got.Results) != 4 {
		t.Fatalf("job: %+v results %v", got.Job, got.Results)
	}
	// primes below 10000 = 1229; shard results must sum to it
	sum := 0
	for _, v := range got.Results {
		var n int
		json.Unmarshal([]byte(v), &n)
		sum += n
	}
	if sum != 1229 {
		t.Fatalf("prime sum %d want 1229", sum)
	}
	ok, count, _ := r.VerifyLedger()
	if !ok || count < 10 {
		t.Fatalf("ledger valid=%v entries=%d", ok, count)
	}
	// tamper detection
	r.ledger[1].Kind = "forged"
	if ok, _, _ := r.VerifyLedger(); ok {
		t.Fatal("tampered ledger verified")
	}
}

func TestWrongResultRejectedAndRescheduled(t *testing.T) {
	srv := httptest.NewServer(NewRouter().Handler())
	defer srv.Close()
	id, token := register(t, srv.URL, "browser", consent())
	post(t, srv.URL+"/api/jobs", Job{Type: "hashchain", Seed: "aios", Iterations: 100, Shards: 1})
	req, _ := http.NewRequest("GET", srv.URL+"/api/nodes/"+id+"/next", nil)
	req.Header.Set("X-Node-Token", token)
	resp, _ := http.DefaultClient.Do(req)
	var a Assignment
	json.NewDecoder(resp.Body).Decode(&a)
	resp.Body.Close()
	resp2, _ := post(t, srv.URL+"/api/assignments/"+a.ID+"/result", map[string]string{"result": "deadbeef"})
	if resp2.StatusCode != 409 {
		t.Fatalf("wrong result: got %d want 409", resp2.StatusCode)
	}
}

func TestRevokeAndConstraints(t *testing.T) {
	r := NewRouter()
	srv := httptest.NewServer(r.Handler())
	defer srv.Close()
	// charging-only node that is not charging gets nothing
	c := consent()
	c.ChargingOnly = true
	id, token := register(t, srv.URL, "pwa", c)
	_, job := post(t, srv.URL+"/api/jobs", Job{Type: "primes", Hi: 1000, Shards: 1})
	if job["status"] != "pending" {
		t.Fatalf("charging-only node scheduled while discharging: %v", job)
	}
	// heartbeat charging=true -> schedule on next job
	req, _ := http.NewRequest("POST", srv.URL+"/api/nodes/"+id+"/heartbeat", bytes.NewReader([]byte(`{"charging":true,"idle":true}`)))
	req.Header.Set("X-Node-Token", token)
	http.DefaultClient.Do(req)
	_, job2 := post(t, srv.URL+"/api/jobs", Job{Type: "primes", Hi: 1000, Shards: 1})
	if job2["status"] != "running" {
		t.Fatalf("charging node not scheduled: %v", job2)
	}
	// revoke cancels pending assignment
	req, _ = http.NewRequest("POST", srv.URL+"/api/nodes/"+id+"/revoke", nil)
	req.Header.Set("X-Node-Token", token)
	resp, _ := http.DefaultClient.Do(req)
	if resp.StatusCode != 200 {
		t.Fatalf("revoke %d", resp.StatusCode)
	}
	r.mu.Lock()
	for _, a := range r.assignments {
		if a.Status == "assigned" {
			t.Fatal("assignment survived revoke")
		}
	}
	r.mu.Unlock()
}

func TestEdgeDispatch(t *testing.T) {
	edge := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		var a Assignment
		json.NewDecoder(req.Body).Decode(&a)
		json.NewEncoder(w).Encode(map[string]string{"result": runShard(a.Shard)})
	}))
	defer edge.Close()
	r := NewRouter()
	srv := httptest.NewServer(r.Handler())
	defer srv.Close()
	resp, _ := post(t, srv.URL+"/api/nodes", map[string]any{"kind": "edge", "endpoint": edge.URL, "consent": consent()})
	if resp.StatusCode != 201 {
		t.Fatalf("edge register %d", resp.StatusCode)
	}
	_, job := post(t, srv.URL+"/api/jobs", Job{Type: "primes", Hi: 5000, Shards: 2})
	jobID := job["id"].(string)
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		r.mu.Lock()
		done := r.jobs[jobID].Status == "complete"
		r.mu.Unlock()
		if done {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatal("edge-dispatched job did not complete")
}

func TestExpiredConsent(t *testing.T) {
	srv := httptest.NewServer(NewRouter().Handler())
	defer srv.Close()
	c := consent()
	c.ExpiresAt = time.Now().Add(-time.Minute)
	resp, _ := post(t, srv.URL+"/api/nodes", map[string]any{"kind": "browser", "consent": c})
	if resp.StatusCode != 400 {
		t.Fatalf("expired consent: got %d want 400", resp.StatusCode)
	}
}
