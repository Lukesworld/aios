package main

import (
	"context"
	"errors"
	"fmt"
	"sync/atomic"
	"testing"
	"time"
)

func TestPoolOrderedResults(t *testing.T) {
	p := NewPool(4)
	defer p.Close()
	jobs := make([]Job, 64)
	for i := range jobs {
		i := i
		jobs[i] = Job{Name: fmt.Sprint(i), Fn: func(ctx context.Context) (any, error) {
			time.Sleep(time.Duration(64-i) * 100 * time.Microsecond) // reverse completion
			return i * i, nil
		}}
	}
	for i, r := range p.Run(context.Background(), jobs) {
		if r.Err != nil || r.Value.(int) != i*i {
			t.Fatalf("idx %d: %+v", i, r)
		}
	}
}

func TestPoolBoundedConcurrency(t *testing.T) {
	p := NewPool(3)
	defer p.Close()
	var cur, max atomic.Int64
	jobs := make([]Job, 30)
	for i := range jobs {
		jobs[i] = Job{Name: "x", Fn: func(ctx context.Context) (any, error) {
			c := cur.Add(1)
			for {
				m := max.Load()
				if c <= m || max.CompareAndSwap(m, c) {
					break
				}
			}
			time.Sleep(2 * time.Millisecond)
			cur.Add(-1)
			return nil, nil
		}}
	}
	p.Run(context.Background(), jobs)
	if max.Load() > 3 {
		t.Fatalf("concurrency %d exceeded bound 3", max.Load())
	}
	if _, peak, done, failed := p.Stats(); peak > 3 || done != 30 || failed != 0 {
		t.Fatalf("stats peak=%d done=%d failed=%d", peak, done, failed)
	}
}

func TestPoolCancel(t *testing.T) {
	p := NewPool(2)
	defer p.Close()
	ctx, cancel := context.WithCancel(context.Background())
	jobs := make([]Job, 20)
	for i := range jobs {
		jobs[i] = Job{Name: "x", Fn: func(ctx context.Context) (any, error) {
			<-ctx.Done()
			return nil, ctx.Err()
		}}
	}
	go func() { time.Sleep(20 * time.Millisecond); cancel() }()
	start := time.Now()
	res := p.Run(ctx, jobs)
	if time.Since(start) > 2*time.Second {
		t.Fatal("cancel did not stop pool promptly")
	}
	for _, r := range res {
		if !errors.Is(r.Err, context.Canceled) {
			t.Fatalf("expected canceled, got %+v", r)
		}
	}
}

func TestPoolPanicRecovered(t *testing.T) {
	p := NewPool(2)
	defer p.Close()
	res := p.Run(context.Background(), []Job{
		{Name: "boom", Fn: func(ctx context.Context) (any, error) { panic("shard died") }},
		{Name: "ok", Fn: func(ctx context.Context) (any, error) { return 7, nil }},
	})
	if res[0].Err == nil || res[1].Value.(int) != 7 {
		t.Fatalf("%+v", res)
	}
}

func TestWorkerSizing(t *testing.T) {
	if CPUWorkers() < 1 || IOWorkers() < CPUWorkers() || IOWorkers() > 64 {
		t.Fatalf("cpu=%d io=%d", CPUWorkers(), IOWorkers())
	}
}

// Benchmark: hash-like CPU work, pool vs serial. Run:
// go test ./fleet/ -bench . -benchmem
func benchJobs(n int) []Job {
	jobs := make([]Job, n)
	for i := range jobs {
		i := i
		jobs[i] = Job{Name: "hash", Fn: func(ctx context.Context) (any, error) {
			x := uint64(i + 1)
			for k := 0; k < 200000; k++ {
				x = x*6364136223846793005 + 1442695040888963407
				x ^= x >> 33
			}
			return x, nil
		}}
	}
	return jobs
}

func BenchmarkPoolCPU(b *testing.B) {
	p := NewPool(CPUWorkers())
	defer p.Close()
	jobs := benchJobs(64)
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		p.Run(context.Background(), jobs)
	}
}

func BenchmarkSerial(b *testing.B) {
	jobs := benchJobs(64)
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		for _, j := range jobs {
			_, _ = j.Fn(context.Background())
		}
	}
}
