package main

import "testing"

func TestRejectAmbiguousProposals(t *testing.T) {
	for _, raw := range []string{
		`{"action":"evaluate","role":"evaluator"}`,
		`{"action":"evaluate","role":"evaluator","generation":null}`,
		`{"action":"evaluate","role":"evaluator","generation":1} {}`,
		`{"action":"evaluate","role":"generator","generation":1}`,
		`{"action":"evaluate","role":"evaluator","Generation":1,"generation":1}`,
		`{"action":"generate_shard","role":"generator","generation":1,"params":{"seed":0,"seed":1}}`,
		`{"action":"generate_shard","role":"generator","generation":1,"params":{"count":201}}`,
	} {
		if _, err := DecodeProposal([]byte(raw)); err == nil {
			t.Errorf("accepted %s", raw)
		}
	}
}
