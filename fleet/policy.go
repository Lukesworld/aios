package main

// Deterministic policy gate: the local model proposes, Go disposes.
// A proposal is untrusted input. It executes only if its action is on
// the allowlist, its role is known, and no denied marker appears in its
// params. Workflow, secret, permission, deploy and spend writes are
// excluded from standing authorisation: denied here unconditionally,
// human yes on a frozen payload required. Mirrors
// orchestrator/orchestrate.py validate_proposal (defence in depth:
// same rules, two independent implementations).

import (
	"encoding/json"
	"fmt"
	"strings"
)

type Proposal struct {
	Action     string                 `json:"action"`
	Role       string                 `json:"role"`
	Generation int                    `json:"generation"`
	Params     map[string]interface{} `json:"params,omitempty"`
}

var allowedActions = map[string]bool{
	"assign_role": true, "generate_shard": true, "evaluate": true,
	"quantize": true, "ledger_append": true, "embed": true,
}

var knownRoles = map[string]bool{
	"curator": true, "orchestrator": true, "administrator": true,
	"generator": true, "embedder": true, "evaluator": true,
	"quantizer": true,
}

var deniedMarkers = []string{
	"workflow", "secret", "permission", "deploy", "spend",
	"token", "credential", ".github/", "push", "merge",
}

// ValidateProposal returns nil if the proposal may execute, else the
// denial reason. Unknown JSON fields are rejected by the caller using
// json.Decoder.DisallowUnknownFields (see DecodeProposal).
func ValidateProposal(p Proposal) error {
	if !allowedActions[p.Action] {
		return fmt.Errorf("action not allowlisted: %q", p.Action)
	}
	if !knownRoles[p.Role] {
		return fmt.Errorf("unknown role: %q", p.Role)
	}
	if p.Generation < 0 || p.Generation > 2147483647 {
		return fmt.Errorf("generation must be non-negative")
	}
	roles := map[string]string{"generate_shard": "generator", "evaluate": "evaluator", "quantize": "quantizer", "ledger_append": "administrator", "embed": "embedder"}
	if p.Action != "assign_role" && roles[p.Action] != p.Role {
		return fmt.Errorf("role mismatch")
	}
	if p.Params != nil {
		for key, value := range p.Params {
			n, ok := value.(json.Number)
			v, err := n.Int64()
			if p.Action != "generate_shard" || !ok || err != nil || !(key == "seed" && v >= 0 && v <= 2147483647 || key == "count" && v >= 1 && v <= 200) {
				return fmt.Errorf("invalid parameter")
			}
		}
		blob, err := json.Marshal(p.Params)
		if err != nil {
			return fmt.Errorf("params not serialisable: %v", err)
		}
		lower := strings.ToLower(string(blob))
		for _, marker := range deniedMarkers {
			if strings.Contains(lower, marker) {
				return fmt.Errorf("denied marker %q in params (human-gated, outside standing authorisation)", marker)
			}
		}
	}
	return nil
}

// DecodeProposal strictly decodes model output: unknown fields deny.
func DecodeProposal(raw []byte) (Proposal, error) {
	var p Proposal
	dec := json.NewDecoder(strings.NewReader(string(raw)))
	var fields map[string]json.RawMessage
	if json.Unmarshal(raw, &fields) != nil || fields["generation"] == nil || string(fields["generation"]) == "null" {
		return p, fmt.Errorf("invalid generation or document")
	}
	for k, v := range fields {
		if (k != "action" && k != "role" && k != "generation" && k != "params") || string(v) == "null" {
			return p, fmt.Errorf("invalid field")
		}
	}
	if err := uniqueObject(dec, 0); err != nil {
		return p, err
	}
	dec = json.NewDecoder(strings.NewReader(string(raw)))
	dec.UseNumber()
	dec.DisallowUnknownFields()
	if err := dec.Decode(&p); err != nil {
		return p, fmt.Errorf("schema decode failed: %v", err)
	}
	if err := ValidateProposal(p); err != nil {
		return p, err
	}
	return p, nil
}

func uniqueObject(d *json.Decoder, depth int) error {
	if depth > 1 {
		return fmt.Errorf("nested params")
	}
	tok, err := d.Token()
	if err != nil || tok != json.Delim('{') {
		return fmt.Errorf("object required")
	}
	seen := map[string]bool{}
	for d.More() {
		k, err := d.Token()
		key, ok := k.(string)
		if err != nil || !ok || seen[key] {
			return fmt.Errorf("duplicate or invalid key")
		}
		seen[key] = true
		if key == "params" {
			if err := uniqueObject(d, depth+1); err != nil {
				return err
			}
		} else {
			var value json.RawMessage
			if err := d.Decode(&value); err != nil {
				return err
			}
		}
	}
	_, err = d.Token()
	return err
}
