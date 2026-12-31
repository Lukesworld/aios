package main

import "testing"

func validPlan() CyclePlan {
	return CyclePlan{Mode: "evolution", CycleMinutes: 51, RowsPerShard: 6,
		RoleMix: map[string]int{"generate": 10, "curate": 4, "eval": 3,
			"quantize": 1, "admin": 1, "orchestrate": 1},
		Inputs: &CycleInputs{ColabAvailable: true, FallbackRate: 0.1, Continuous: "on", DailyBudgetRemaining: 8, GenerationsRemaining: 100}}
}

func TestCyclePlanValid(t *testing.T) {
	if err := ValidateCyclePlan(validPlan()); err != nil {
		t.Fatal(err)
	}
}

func TestCyclePlanDenials(t *testing.T) {
	cases := []func(*CyclePlan){
		func(p *CyclePlan) { p.CycleMinutes = 500 },
		func(p *CyclePlan) { p.CycleMinutes = 4 },
		func(p *CyclePlan) { p.Mode = "pulse" },    // 51 > pulse cap
		func(p *CyclePlan) { p.CycleMinutes = 10 }, // evolution < 15
		func(p *CyclePlan) { p.RowsPerShard = 7 },
		func(p *CyclePlan) { p.RoleMix["generate"] = 13 }, // bound + sum
		func(p *CyclePlan) { p.RoleMix["curate"] = 5 },    // sum 21
		func(p *CyclePlan) { p.RoleMix["generate"], p.RoleMix["eval"] = 9, 4 },
		func(p *CyclePlan) { delete(p.RoleMix, "eval") },
		func(p *CyclePlan) { p.Inputs.FallbackRate = 0.9 },
		func(p *CyclePlan) { p.Inputs.FailureStreak = 1 },
		func(p *CyclePlan) { p.Inputs.ColabAvailable = false },
		func(p *CyclePlan) { p.Mode = "hold" }, // hold minutes != 0
		func(p *CyclePlan) { p.Mode = "turbo" },
		func(p *CyclePlan) { p.Inputs = nil },
		func(p *CyclePlan) { p.Inputs.Continuous = "off" },
		func(p *CyclePlan) { p.Inputs.DailyBudgetRemaining = 0 },
		func(p *CyclePlan) { p.Inputs.GenerationsRemaining = 0 },
	}
	for i, mut := range cases {
		p := validPlan()
		mut(&p)
		if err := ValidateCyclePlan(p); err == nil {
			t.Errorf("case %d: expected denial", i)
		}
	}
}

func TestCyclePlanHoldAndPulse(t *testing.T) {
	p := validPlan()
	p.Mode, p.CycleMinutes = "hold", 0
	if err := ValidateCyclePlan(p); err != nil {
		t.Fatal(err)
	}
	p.Mode, p.CycleMinutes = "pulse", 5
	if err := ValidateCyclePlan(p); err != nil {
		t.Fatal(err)
	}
}
