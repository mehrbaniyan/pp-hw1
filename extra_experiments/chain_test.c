#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define MAX_WORKERS 64
#define DEFAULT_ITERS UINT64_C(500000000)
#define CHAINS_PER_WORKER 4

typedef struct {
    int cpu;
    uint64_t iters;
    int run_number;
    pthread_barrier_t *start_barrier;
    pthread_barrier_t *finish_barrier;
    int affinity_rc;
    int cpu_start;
    int cpu_end;
    double thread_cpu_seconds;
    uint64_t checksum;
} worker_t;

static int barrier_wait_checked(pthread_barrier_t *barrier)
{
    int rc = pthread_barrier_wait(barrier);
    if (rc != 0 && rc != PTHREAD_BARRIER_SERIAL_THREAD) {
        fprintf(stderr, "pthread_barrier_wait failed: %s\n", strerror(rc));
        return -1;
    }
    return 0;
}

static double timespec_diff_seconds(struct timespec a, struct timespec b)
{
    return (double)(b.tv_sec - a.tv_sec) +
           (double)(b.tv_nsec - a.tv_nsec) / 1.0e9;
}

#if defined(__GNUC__) || defined(__clang__)
__attribute__((noinline))
#endif
static uint64_t run_four_independent_chains(uint64_t iters)
{
    /*
     * Four independent recurrence chains. Unsigned overflow is defined in C.
     * The final values are combined and returned, so the calculations are
     * observable and cannot be removed as dead code.
     */
    uint64_t a = UINT64_C(0x123456789abcdef1);
    uint64_t b = UINT64_C(0xfedcba9876543211);
    uint64_t c = UINT64_C(0x3141592653589793);
    uint64_t d = UINT64_C(0x2718281828459045);

    const uint64_t ma = UINT64_C(0x9e3779b185ebca87);
    const uint64_t mb = UINT64_C(0xc2b2ae3d27d4eb4f);
    const uint64_t mc = UINT64_C(0x165667b19e3779f9);
    const uint64_t md = UINT64_C(0x85ebca77c2b2ae63);

    const uint64_t aa = UINT64_C(0xda942042e4dd58b5);
    const uint64_t ab = UINT64_C(0xa24baed4963ee407);
    const uint64_t ac = UINT64_C(0x9fb21c651e98df25);
    const uint64_t ad = UINT64_C(0xc13fa9a902a6328f);

    for (uint64_t i = 0; i < iters; ++i) {
        a = a * ma + aa;
        b = b * mb + ab;
        c = c * mc + ac;
        d = d * md + ad;
    }

    /* Mix all four final states so every chain contributes to the result. */
    return a ^ ((b << 13) | (b >> 51)) ^
           ((c << 29) | (c >> 35)) ^
           ((d << 47) | (d >> 17));
}

static void *worker_main(void *opaque)
{
    worker_t *w = (worker_t *)opaque;

    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(w->cpu, &set);
    w->affinity_rc = pthread_setaffinity_np(pthread_self(), sizeof(set), &set);

    if (barrier_wait_checked(w->start_barrier) != 0)
        return NULL;

    w->cpu_start = sched_getcpu();

    struct timespec cpu_t0, cpu_t1;
    (void)clock_gettime(CLOCK_THREAD_CPUTIME_ID, &cpu_t0);

    w->checksum = run_four_independent_chains(w->iters);

    (void)clock_gettime(CLOCK_THREAD_CPUTIME_ID, &cpu_t1);
    w->cpu_end = sched_getcpu();
    w->thread_cpu_seconds = timespec_diff_seconds(cpu_t0, cpu_t1);

    if (barrier_wait_checked(w->finish_barrier) != 0)
        return NULL;

    return NULL;
}

static int parse_cpu_list(const char *text, int *cpus, int *count)
{
    char *copy = strdup(text);
    if (!copy)
        return -1;

    int n = 0;
    char *saveptr = NULL;
    char *token = strtok_r(copy, ",", &saveptr);

    while (token) {
        char *end = NULL;
        errno = 0;
        long value = strtol(token, &end, 10);

        if (errno != 0 || end == token || *end != '\0' ||
            value < 0 || value >= CPU_SETSIZE || n >= MAX_WORKERS) {
            free(copy);
            return -1;
        }

        for (int i = 0; i < n; ++i) {
            if (cpus[i] == (int)value) {
                free(copy);
                return -1;
            }
        }

        cpus[n++] = (int)value;
        token = strtok_r(NULL, ",", &saveptr);
    }

    free(copy);

    if (n == 0)
        return -1;

    *count = n;
    return 0;
}

static int cpu_is_allowed(int cpu)
{
    cpu_set_t allowed;
    CPU_ZERO(&allowed);

    if (sched_getaffinity(0, sizeof(allowed), &allowed) != 0)
        return 0;

    return CPU_ISSET(cpu, &allowed);
}

static void print_usage(const char *program)
{
    fprintf(stderr,
            "Usage: %s --cpus CPU[,CPU...] [--iters N] [--run N]\n"
            "Example: %s --cpus 0,1 --iters 500000000 --run 1\n",
            program, program);
}

int main(int argc, char **argv)
{
    int cpus[MAX_WORKERS];
    int nworkers = 0;
    const char *requested_cpu_text = NULL;
    uint64_t iters = DEFAULT_ITERS;
    int run_number = 1;

    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--cpus") == 0 && i + 1 < argc) {
            requested_cpu_text = argv[++i];
            if (parse_cpu_list(requested_cpu_text, cpus, &nworkers) != 0) {
                fprintf(stderr, "Invalid CPU list.\n");
                print_usage(argv[0]);
                return 2;
            }
        } else if (strcmp(argv[i], "--iters") == 0 && i + 1 < argc) {
            char *end = NULL;
            errno = 0;
            unsigned long long value = strtoull(argv[++i], &end, 10);
            if (errno != 0 || end == argv[i] || *end != '\0' || value == 0) {
                fprintf(stderr, "Invalid iteration count.\n");
                return 2;
            }
            iters = (uint64_t)value;
        } else if (strcmp(argv[i], "--run") == 0 && i + 1 < argc) {
            char *end = NULL;
            long value = strtol(argv[++i], &end, 10);
            if (end == argv[i] || *end != '\0' || value < 1 || value > 1000000) {
                fprintf(stderr, "Invalid run number.\n");
                return 2;
            }
            run_number = (int)value;
        } else {
            print_usage(argv[0]);
            return 2;
        }
    }

    if (nworkers == 0) {
        print_usage(argv[0]);
        return 2;
    }

    for (int i = 0; i < nworkers; ++i) {
        if (!cpu_is_allowed(cpus[i])) {
            fprintf(stderr,
                    "CPU %d is not in this process's allowed affinity mask. "
                    "Run the program with taskset -c covering all requested CPUs.\n",
                    cpus[i]);
            return 2;
        }
    }

    pthread_t threads[MAX_WORKERS];
    worker_t workers[MAX_WORKERS];
    pthread_barrier_t start_barrier, finish_barrier;

    int rc = pthread_barrier_init(&start_barrier, NULL, (unsigned)nworkers + 1U);
    if (rc != 0) {
        fprintf(stderr, "pthread_barrier_init(start) failed: %s\n", strerror(rc));
        return 2;
    }

    rc = pthread_barrier_init(&finish_barrier, NULL, (unsigned)nworkers + 1U);
    if (rc != 0) {
        fprintf(stderr, "pthread_barrier_init(finish) failed: %s\n", strerror(rc));
        (void)pthread_barrier_destroy(&start_barrier);
        return 2;
    }

    memset(workers, 0, sizeof(workers));

    for (int i = 0; i < nworkers; ++i) {
        workers[i].cpu = cpus[i];
        workers[i].iters = iters;
        workers[i].run_number = run_number;
        workers[i].start_barrier = &start_barrier;
        workers[i].finish_barrier = &finish_barrier;

        rc = pthread_create(&threads[i], NULL, worker_main, &workers[i]);
        if (rc != 0) {
            fprintf(stderr, "pthread_create failed: %s\n", strerror(rc));
            /*
             * The process exits immediately; waiting workers are terminated
             * with the process, avoiding a barrier wait on a missing worker.
             */
            return 2;
        }
    }

    struct timespec wall_t0, wall_t1;
    (void)clock_gettime(CLOCK_MONOTONIC, &wall_t0);

    if (barrier_wait_checked(&start_barrier) != 0)
        return 2;
    if (barrier_wait_checked(&finish_barrier) != 0)
        return 2;

    (void)clock_gettime(CLOCK_MONOTONIC, &wall_t1);

    double elapsed = timespec_diff_seconds(wall_t0, wall_t1);
    double worker_cpu_sum = 0.0;
    int pin_ok = 1;
    uint64_t checksum = 0;

    for (int i = 0; i < nworkers; ++i) {
        (void)pthread_join(threads[i], NULL);
        worker_cpu_sum += workers[i].thread_cpu_seconds;
        checksum += workers[i].checksum;

        if (workers[i].affinity_rc != 0 ||
            workers[i].cpu_start != workers[i].cpu ||
            workers[i].cpu_end != workers[i].cpu) {
            pin_ok = 0;
        }
    }

    (void)pthread_barrier_destroy(&start_barrier);
    (void)pthread_barrier_destroy(&finish_barrier);

    if (iters > UINT64_MAX / ((uint64_t)nworkers * CHAINS_PER_WORKER)) {
        fprintf(stderr, "Iteration count is too large for the operation counter.\n");
        return 2;
    }
    uint64_t total_mul = (uint64_t)nworkers * iters * CHAINS_PER_WORKER;
    double throughput_mmul_s =
        elapsed > 0.0 ? (double)total_mul / elapsed / 1.0e6 : 0.0;
    double cpu_utilization = elapsed > 0.0 ? worker_cpu_sum / elapsed : 0.0;

    char cpu_text[24 * MAX_WORKERS];
    size_t used = 0;
    cpu_text[0] = '\0';
    for (int i = 0; i < nworkers; ++i) {
        int written = snprintf(cpu_text + used, sizeof(cpu_text) - used,
                               "%s%d:%d-%d",
                               i == 0 ? "" : ";",
                               workers[i].cpu,
                               workers[i].cpu_start,
                               workers[i].cpu_end);
        if (written < 0 || (size_t)written >= sizeof(cpu_text) - used)
            break;
        used += (size_t)written;
    }

    /*
     * CSV columns:
     * run,requested_cpus,threads,iters_per_chain,total_multiply_operations,
     * elapsed_s,total_Mmul_per_s,worker_cpu_s_sum,cpu_utilization,
     * observed_cpu_start_end,pin_ok,checksum
     */
    printf("%d,\"%s\",%d,%" PRIu64 ",%" PRIu64
           ",%.9f,%.3f,%.9f,%.3f,\"%s\",%d,0x%016" PRIx64 "\n",
           run_number, requested_cpu_text, nworkers, iters, total_mul,
           elapsed, throughput_mmul_s, worker_cpu_sum, cpu_utilization,
           cpu_text, pin_ok, checksum);

    if (!pin_ok) {
        fprintf(stderr,
                "WARNING: at least one worker did not remain on its requested CPU. "
                "Do not treat this row as a valid pinned placement result.\n");
        return 3;
    }

    return 0;
}
