package main

// Dynamic cycle bounds: model/controller proposes, Go disposes.
// Mirror of self/dynamic_cycle.py validate_plan (defence in depth).
// Bounds are constitution, not preference: 5-60min, pulse <=10,
// evolution >=15, rows 1-6, role mix sums to 20 runners,
// fallback>0.5 or no Colab heart can never evolve, hold = 0min.

import (
	"encoding/json"
	"fmt"
	"strings"
)

type CyclePlan struct {
	Mode          string          `json:"mode"`
	CycleMinutes  int             `json:"cycle_minutes"`
	RowsPerShard  int             `json:"rows_per_shard"`
	RoleMix       map[string]int  `json:"role_mix"`
	Inputs        *CycleInputs    `json:"inputs,omitempty"`
	FleetParallel *int            `json:"fleet_parallel_min,omitempty"`
	Assemble      *int            `json:"assemble_min,omitempty"`
	Bias          json.RawMessage `json:"bias,omitempty"`
	Appetite      *float64        `json:"appetite,omitempty"`
	Overhead      *int            `json:"overhead_min,omitempty"`
	Reasons       []string        `json:"reasons,omitempty"`
	Proposal      *string         `json:"proposal,omitempty"`
	Allow         *bool           `json:"allow,omitempty"`
	DecisionID    string          `json:"decision_id,omitempty"`
}

type CycleInputs struct {
	TokS                 float64 `json:"tok_s"`
	CacheWarm            bool    `json:"cache_warm"`
	EvalGainSlope        float64 `json:"eval_gain_slope"`
	FallbackRate         float64 `json:"fallback_rate"`
	DatasetRows          int     `json:"dataset_rows"`
	ColabAvailable       bool    `json:"colab_available"`
	Continuous           string  `json:"continuous"`
	DailyBudgetRemaining int     `json:"daily_budget_remaining"`
	GenerationsRemaining int     `json:"generations_remaining"`
	FailureStreak        int     `json:"failure_streak"`
}

var roleBounds = map[string][2]int{
	"generate": {10, 10}, "curate": {4, 4}, "eval": {3, 3},
	"quantize": {1, 1}, "admin": {1, 1}, "orchestrate": {1, 1},
}

func ValidateCyclePlan(p CyclePlan) error {
	if p.Mode != "pulse" && p.Mode != "evolution" && p.Mode != "hold" {
		return fmt.Errorf("unknown mode %q", p.Mode)
	}
	if p.Mode == "hold" {
		if p.CycleMinutes != 0 {
			return fmt.Errorf("hold minutes must be 0")
		}
	} else {
		if p.CycleMinutes < 5 || p.CycleMinutes > 60 {
			return fmt.Errorf("cycle minutes %d outside 5-60", p.CycleMinutes)
		}
		if p.Mode == "pulse" && p.CycleMinutes > 10 {
			return fmt.Errorf("pulse %d > 10", p.CycleMinutes)
		}
		if p.Mode == "evolution" && p.CycleMinutes < 15 {
			return fmt.Errorf("evolution %d < 15", p.CycleMinutes)
		}
	}
	if p.RowsPerShard < 1 || p.RowsPerShard > 6 {
		return fmt.Errorf("rows_per_shard %d outside 1-6", p.RowsPerShard)
	}
	if len(p.RoleMix) != len(roleBounds) {
		return fmt.Errorf("role_mix must have exactly %d roles", len(roleBounds))
	}
	sum := 0
	for role, n := range p.RoleMix {
		b, ok := roleBounds[role]
		if !ok {
			return fmt.Errorf("unknown role %q", role)
		}
		if n < b[0] || n > b[1] {
			return fmt.Errorf("role %s=%d outside %d-%d", role, n, b[0], b[1])
		}
		sum += n
	}
	if sum != 20 {
		return fmt.Errorf("role_mix sums to %d, must be 20 runners", sum)
	}
	if p.Inputs == nil {
		return fmt.Errorf("inputs required: brakes cannot be verified without them")
	}
	if p.Mode != "hold" && p.Inputs.FailureStreak >= 1 && p.RowsPerShard > 2 {
		return fmt.Errorf("prior failed/unresolved cycle requires rows<=2")
	}
	if p.Mode == "evolution" {
		if p.Inputs.FallbackRate > 0.5 {
			return fmt.Errorf("fallback>0.5 cannot evolve")
		}
		if !p.Inputs.ColabAvailable {
			return fmt.Errorf("no Colab heart cannot evolve")
		}
	}
	// Brakes always win, at validator layer too.
	if p.Mode != "hold" {
		if p.Inputs.Continuous != "on" {
			return fmt.Errorf("kill-switch off cannot run")
		}
		if p.Inputs.DailyBudgetRemaining <= 0 {
			return fmt.Errorf("daily budget exhausted cannot run")
		}
		if p.Inputs.GenerationsRemaining <= 0 {
			return fmt.Errorf("max generations cannot run")
		}
	}
	if p.Allow != nil && *p.Allow != (p.Mode != "hold") {
		return fmt.Errorf("allow inconsistent with mode")
	}
	if p.Mode != "hold" && p.FleetParallel != nil {
		if p.Assemble == nil || *p.FleetParallel+*p.Assemble != p.CycleMinutes || *p.Assemble < 0 {
			return fmt.Errorf("fleet+assemble must equal cycle_minutes, assemble >= 0")
		}
	}
	return nil
}

func DecodeCyclePlan(raw []byte) (CyclePlan, error) {
	var p CyclePlan
	dec := json.NewDecoder(strings.NewReader(string(raw)))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&p); err != nil {
		return p, fmt.Errorf("cycle plan decode: %v", err)
	}
	if dec.More() {
		return p, fmt.Errorf("trailing data after cycle plan")
	}
	return p, ValidateCyclePlan(p)
}
