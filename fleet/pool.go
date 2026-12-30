package main

// Bounded goroutine pool: the fleet orchestrator's concurrency core.
//
// Maximising goroutines does not mean unbounded goroutines. On a
// 4-vCPU runner, CPU-bound work saturates at GOMAXPROCS workers;
// beyond that, extra goroutines only add scheduling + stack memory.
// IO-bound work (downloads, artefact handoff, ledger pushes) hides
// latency with more workers, capped so memory stays bounded.
// Every job runs under context.Context: cancel stops queued work,
// running jobs see ctx.Done(). A panicking job is recovered and
// returned as an error -- one shard never kills the fleet.
// Results are index-ordered regardless of completion order, so
// assemble/dedupe downstream stays deterministic.

import (
	"context"
	"fmt"
	"runtime"
	"sync"
	"sync/atomic"
)

// Job is one unit of fleet work. Fn must honour ctx cancellation.
type Job struct {
	Name string
	Fn   func(ctx context.Context) (any, error)
}

// Result is a Job outcome, index-aligned with the submitted slice.
type Result struct {
	Name  string
	Value any
	Err   error
}

// CPUWorkers sizes a pool for CPU-bound work: one worker per core
// the Go runtime may use. On Actions runners GOMAXPROCS=4.
func CPUWorkers() int {
	n := runtime.GOMAXPROCS(0)
	if n < 1 {
		return 1
	}
	return n
}

// IOWorkers sizes a pool for latency-bound work: 4x cores, capped
// at 64 so queued buffers + stacks stay bounded on 16GB runners.
func IOWorkers() int {
	n := 4 * CPUWorkers()
	if n > 64 {
		return 64
	}
	return n
}

// Pool is a bounded worker pool over a jobs channel (backpressure:
// Submit blocks when the queue is full, or fails on ctx cancel).
type Pool struct {
	workers  int
	jobs     chan task
	wg       sync.WaitGroup
	closed   atomic.Bool
	inflight atomic.Int64
	peak     atomic.Int64
	done     atomic.Int64
	failed   atomic.Int64
}

type task struct {
	ctx context.Context
	idx int
	job Job
	out []Result
	ack *sync.WaitGroup
}

// NewPool starts `workers` goroutines (clamped >=1). Queue depth
// defaults to 4x workers: enough to hide dispatch jitter, small
// enough that a stalled consumer applies backpressure fast.
func NewPool(workers int) *Pool {
	if workers < 1 {
		workers = 1
	}
	p := &Pool{workers: workers, jobs: make(chan task, 4*workers)}
	for i := 0; i < workers; i++ {
		p.wg.Add(1)
		go p.worker()
	}
	return p
}

func (p *Pool) worker() {
	defer p.wg.Done()
	for t := range p.jobs {
		p.run(t)
	}
}

func (p *Pool) run(t task) {
	defer t.ack.Done()
	cur := p.inflight.Add(1)
	for { // peak = max(peak, cur), lock-free
		old := p.peak.Load()
		if cur <= old || p.peak.CompareAndSwap(old, cur) {
			break
		}
	}
	defer p.inflight.Add(-1)
	res := Result{Name: t.job.Name}
	if err := t.ctx.Err(); err != nil {
		res.Err = err // cancelled before start: never runs
	} else {
		func() {
			defer func() {
				if r := recover(); r != nil {
					res.Err = fmt.Errorf("job %q panicked: %v", t.job.Name, r)
				}
			}()
			res.Value, res.Err = t.job.Fn(t.ctx)
		}()
	}
	if res.Err != nil {
		p.failed.Add(1)
	}
	p.done.Add(1)
	t.out[t.idx] = res // disjoint index per task: race-free by construction
}

// Run submits all jobs and waits, returning index-ordered results.
// If ctx is cancelled, unsubmitted jobs get ctx.Err() and running
// jobs observe cancellation; Run still returns every result slot.
func (p *Pool) Run(ctx context.Context, jobs []Job) []Result {
	out := make([]Result, len(jobs))
	var ack sync.WaitGroup
	submitted := 0
	for i, job := range jobs {
		ack.Add(1)
		select {
		case p.jobs <- task{ctx: ctx, idx: i, job: job, out: out, ack: &ack}:
			submitted++
		case <-ctx.Done():
			ack.Done()
			out[i] = Result{Name: job.Name, Err: ctx.Err()}
			for j := i + 1; j < len(jobs); j++ {
				out[j] = Result{Name: jobs[j].Name, Err: ctx.Err()}
			}
			ack.Wait()
			return out
		}
	}
	_ = submitted
	ack.Wait()
	return out
}

// Close drains the queue and stops workers. Idempotent.
func (p *Pool) Close() {
	if p.closed.CompareAndSwap(false, true) {
		close(p.jobs)
		p.wg.Wait()
	}
}

// Stats reports pool counters for provenance/ledger.
func (p *Pool) Stats() (workers int, peak, done, failed int64) {
	return p.workers, p.peak.Load(), p.done.Load(), p.failed.Load()
}
