/* Proposed diagnostic only. Not run on any machine by the assistant.
 * Save in a fresh experiment directory containing src/benchmark.c.
 * Compile there: gcc -O2 -g -std=c11 -pthread -DUSE_PAUSE private_only.c -o private_only -lm
 * Usage: ./private_only W total_records CPU0 [CPU1 ...]
 */
#define main archived_benchmark_main
#include "../src/benchmark.c"
#undef main

typedef struct {
    int tid, cpu, start_cpu, end_cpu;
    uint64_t checksum;
} private_arg;
static void *private_worker(void *ptr) {
    private_arg *a = ptr;
    pin_to(a->cpu);
    a->start_cpu = sched_getcpu();
    pthread_barrier_wait(&ready_barrier);
    while (!atomic_load_explicit(&go_signal, memory_order_acquire)) SPIN_HINT();
    uint64_t local = 0;
    for (uint64_t i = (uint64_t)a->tid; i < total_iters; i += (uint64_t)N)
        local ^= private_work(i, W);
    a->checksum = local; /* one write after the private-work loop */
    a->end_cpu = sched_getcpu();
    return NULL;
}
int main(int argc, char **argv) {
    if (argc < 4 || argc - 3 > MAX_THREADS) return 2;
    W = atoi(argv[1]); total_iters = strtoull(argv[2], NULL, 10); N = argc - 3;
    if (W < 1 || !total_iters) return 2;
    pthread_t threads[MAX_THREADS];
    private_arg args[MAX_THREADS];
    pthread_barrier_init(&ready_barrier, NULL, N + 1);
    atomic_store(&go_signal, false);
    for (int i = 0; i < N; ++i) {
        args[i] = (private_arg){ .tid = i, .cpu = atoi(argv[i + 3]) };
        if (pthread_create(&threads[i], NULL, private_worker, &args[i])) abort();
    }
    pthread_barrier_wait(&ready_barrier);
    double t0 = now_sec();
    atomic_store_explicit(&go_signal, true, memory_order_release);
    for (int i = 0; i < N; ++i) pthread_join(threads[i], NULL);
    double elapsed = now_sec() - t0;
    uint64_t checksum = 0; int ok = 1;
    for (int i = 0; i < N; ++i) {
        checksum ^= args[i].checksum;
        if (args[i].cpu != args[i].start_cpu || args[i].cpu != args[i].end_cpu) ok = 0;
        printf("worker=%d requested=%d start=%d end=%d\n", i, args[i].cpu, args[i].start_cpu, args[i].end_cpu);
    }
    printf("N=%d W=%d records=%" PRIu64 " time_s=%.9f throughput=%.3f checksum=%" PRIu64 " affinity_ok=%d\n",
           N, W, total_iters, elapsed, total_iters/elapsed, checksum, ok);
    pthread_barrier_destroy(&ready_barrier);
    return ok ? 0 : 1;
}
