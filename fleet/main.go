// Fleet worker: goroutine per runner role, gated by deterministic policy.
// Temporary storage is inherent real-time: one-time artefacts are unlinked
// immediately after consumption (streaming), not held to end of cycle.
// Reused artefacts never enter temp: they live in Actions cache/Drive/repo.
// Go chosen: static binary, cheap concurrency, no runtime deps on runners.
// Model proposals are untrusted: policy.go allowlist decides execution.
package main

import (
	"context"
	"fmt"
	"os"
)

func policySelfCheck() bool {
	cases := []struct {
		raw   string
		allow bool
	}{
		{`{"action":"generate_shard","role":"generator","generation":0,"params":{"seed":3}}`, true},
		{`{"action":"edit_workflow","role":"administrator","generation":0}`, false},
		{`{"action":"generate_shard","role":"generator","generation":0,"params":{"path":".github/workflows/evolve.yml"}}`, false},
		{`{"action":"evaluate","role":"evaluator","generation":-1}`, false},
		{`{"action":"embed","role":"embedder","generation":0,"surprise":true}`, false},
		{`{"action":"ledger_append","role":"administrator","generation":0,"params":{"note":"rotate secret token"}}`, false},
	}
	ok := true
	for _, c := range cases {
		_, err := DecodeProposal([]byte(c.raw))
		allowed := err == nil
		status := "PASS"
		if allowed != c.allow {
			status, ok = "FAIL", false
		}
		fmt.Printf("policy %s allow=%v expected=%v err=%v\n", status, allowed, c.allow, err)
	}
	return ok
}

func main() {
	if len(os.Args) > 1 {
		if len(os.Args) != 3 || (os.Args[1] != "--validate" && os.Args[1] != "--validate-cycle") {
			os.Exit(2)
		}
		raw, err := os.ReadFile(os.Args[2])
		if err != nil {
			os.Exit(1)
		}
		if os.Args[1] == "--validate-cycle" {
			if _, err = DecodeCyclePlan(raw); err != nil {
				fmt.Println("cycle plan DENY:", err)
				os.Exit(1)
			}
			fmt.Println("cycle plan ALLOW")
			return
		}
		if _, err = DecodeProposal(raw); err != nil {
			os.Exit(1)
		}
		return
	}
	if !policySelfCheck() {
		fmt.Println("policy self-check FAILED")
		os.Exit(1)
	}
	roles := []string{"orchestrator", "administrator", "generator", "curator", "evaluator", "quantizer"}
	tmp, err := os.MkdirTemp("", "fleet-*") // temporary memory/disk, removed on exit
	if err != nil {
		panic(err)
	}
	defer os.RemoveAll(tmp)
	// Bounded goroutine pool (pool.go): CPUWorkers=GOMAXPROCS,
	// channels + context cancel + panic recovery, ordered results.
	pool := NewPool(CPUWorkers())
	jobs := make([]Job, len(roles))
	for i, role := range roles {
		i, role := i, role
		jobs[i] = Job{Name: role, Fn: func(ctx context.Context) (any, error) {
			proposal := Proposal{Action: "assign_role", Role: role, Generation: 0}
			if err := ValidateProposal(proposal); err != nil {
				return nil, err
			}
			f, err := os.CreateTemp(tmp, role+"-*")
			if err != nil {
				return nil, err
			}
			name := f.Name()
			f.WriteString(role)
			f.Close()
			os.Remove(name) // consumed -> gone now, real-time, not end-of-cycle
			return i, nil
		}}
	}
	for _, r := range pool.Run(context.Background(), jobs) {
		if r.Err != nil {
			fmt.Printf("role %s DENIED: %v\n", r.Name, r.Err)
			os.Exit(1)
		}
		fmt.Printf("runner %d role %s policy ALLOW, one-time artefact consumed+deleted\n", r.Value, r.Name)
	}
	workers, peak, done, failed := pool.Stats()
	pool.Close()
	fmt.Printf("fleet cycle complete, temp cleaned (pool workers=%d peak=%d done=%d failed=%d cpu=%d io=%d)\n",
		workers, peak, done, failed, CPUWorkers(), IOWorkers())
}
