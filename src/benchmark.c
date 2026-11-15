#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <math.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>
#ifdef USE_PAUSE
#if defined(__x86_64__) || defined(__i386__)
#include <immintrin.h>
#define SPIN_HINT() _mm_pause()
#elif defined(__aarch64__)
#define SPIN_HINT() __asm__ volatile("yield")
#else
#define SPIN_HINT() ((void)0)
#endif
#else
#define SPIN_HINT() ((void)0)
#endif
#define NBUCKETS 64
#define MAX_THREADS 512

typedef struct {
    uint64_t hist[NBUCKETS];
    uint64_t total;
    uint64_t max_score;
} shared_t;
/* Only the intentionally racy experiment uses volatile fields. */
typedef struct {
    volatile uint64_t hist[NBUCKETS];
    volatile uint64_t total;
    volatile uint64_t max_score;
} shared_volatile_t;

static volatile uint64_t prevent_elision;
static inline uint64_t splitmix64(uint64_t *s) {
    uint64_t z = (*s += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}
static __attribute__((noinline)) uint64_t private_work(uint64_t i, int W) {
    uint64_t rec[8], seed = i;
    for (int j = 0; j < 8; j++) rec[j] = splitmix64(&seed);
    const uint8_t *p = (const uint8_t *)rec;
    uint64_t h = 1469598103934665603ULL;
    for (int r = 0; r < W; r++)
        for (int j = 0; j < 64; j++) { h ^= p[j]; h *= 1099511628211ULL; }
    return h;
}
static __attribute__((noinline)) void shared_work(shared_t *S, uint64_t h, int C) {
    uint64_t x = h;
    for (int k = 0; k < C; k++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
        S->hist[x >> 58]++;
    }
    S->total++;
    if (h > S->max_score) S->max_score = h;
}
static __attribute__((noinline)) void shared_work_volatile(shared_volatile_t *S, uint64_t h, int C) {
    uint64_t x = h;
    for (int k = 0; k < C; k++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
        S->hist[x >> 58]++;
    }
    S->total++;
    if (h > S->max_score) S->max_score = h;
}
static double now_sec(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + 1e-9 * ts.tv_nsec;
}
static long long csw(struct rusage *u) { return (long long)u->ru_nvcsw + (long long)u->ru_nivcsw; }
static double cpu_ms(struct rusage *u) {
    return 1000.0 * (u->ru_utime.tv_sec + u->ru_utime.tv_usec * 1e-6 +
                     u->ru_stime.tv_sec + u->ru_stime.tv_usec * 1e-6);
}

typedef enum { L_SERIAL, L_NONE, L_TAS, L_TTAS, L_BACKOFF, L_TICKET, L_MUTEX } lock_id;
typedef struct {
    atomic_flag tas;
    atomic_int ttas;
    atomic_uint next_ticket, serving;
    pthread_mutex_t mutex;
} all_locks;
static all_locks L;
static void locks_init(void) {
    atomic_flag_clear(&L.tas);
    atomic_init(&L.ttas, 0);
    atomic_init(&L.next_ticket, 0);
    atomic_init(&L.serving, 0);
    pthread_mutex_init(&L.mutex, NULL);
}
static inline void lock_take(lock_id type) {
    switch (type) {
    case L_TAS:
        while (atomic_flag_test_and_set_explicit(&L.tas, memory_order_acquire)) SPIN_HINT();
        break;
    case L_TTAS:
    case L_BACKOFF: {
        unsigned delay = 16;
        for (;;) {
            while (atomic_load_explicit(&L.ttas, memory_order_relaxed)) SPIN_HINT();
            int expected = 0;
            if (atomic_compare_exchange_weak_explicit(&L.ttas, &expected, 1,
                    memory_order_acquire, memory_order_relaxed)) break;
            if (type == L_BACKOFF) {
                for (unsigned i = 0; i < delay; ++i) SPIN_HINT();
                if (delay < 1024) delay *= 2;
            }
        }
        break;
    }
    case L_TICKET: {
        unsigned ticket = atomic_fetch_add_explicit(&L.next_ticket, 1, memory_order_relaxed);
        while (atomic_load_explicit(&L.serving, memory_order_acquire) != ticket) SPIN_HINT();
        break;
    }
    case L_MUTEX: pthread_mutex_lock(&L.mutex); break;
    default: break;
    }
}
static inline void lock_drop(lock_id type) {
    switch (type) {
    case L_TAS: atomic_flag_clear_explicit(&L.tas, memory_order_release); break;
    case L_TTAS: case L_BACKOFF: atomic_store_explicit(&L.ttas, 0, memory_order_release); break;
    case L_TICKET: atomic_fetch_add_explicit(&L.serving, 1, memory_order_release); break;
    case L_MUTEX: pthread_mutex_unlock(&L.mutex); break;
    default: break;
    }
}
static lock_id parse_lock(const char *s) {
    if (!strcmp(s,"serial")) return L_SERIAL;
    if (!strcmp(s,"nolock")) return L_NONE;
    if (!strcmp(s,"tas")) return L_TAS;
    if (!strcmp(s,"ttas")) return L_TTAS;
    if (!strcmp(s,"backoff")) return L_BACKOFF;
    if (!strcmp(s,"ticket")) return L_TICKET;
    if (!strcmp(s,"mutex")) return L_MUTEX;
    fprintf(stderr,"unknown lock %s\n",s); exit(2);
}
static void pin_to(int cpu) {
    if (cpu < 0) return;
    cpu_set_t set; CPU_ZERO(&set); CPU_SET(cpu, &set);
    if (sched_setaffinity(0, sizeof(set), &set) != 0)
        fprintf(stderr, "WARN: pin CPU %d: %s\n", cpu, strerror(errno));
}
static int N, W, C, iter_n;
static uint64_t total_iters;
static shared_t S;
static shared_volatile_t VS;
static lock_id lock_type;
static pthread_barrier_t ready_barrier;
static atomic_bool go_signal;
static atomic_int finished;
typedef struct { int tid, cpu, observed_start, observed_end; uint64_t count; } thread_arg;
static void sync_start(thread_arg *a) {
    pin_to(a->cpu);
    a->observed_start=sched_getcpu();
    pthread_barrier_wait(&ready_barrier);
    while (!atomic_load_explicit(&go_signal, memory_order_acquire)) SPIN_HINT();
}
static void *worker_main(void *ptr) {
    thread_arg *a = ptr;
    sync_start(a);
    for (uint64_t i = (uint64_t)a->tid; i < total_iters; i += (uint64_t)N) {
        uint64_t h = private_work(i, W);
        if (lock_type == L_NONE) {
            shared_work_volatile(&VS, h, C);
        } else {
            lock_take(lock_type);
            shared_work(&S, h, C);
            lock_drop(lock_type);
        }
        ++a->count;
    }
    atomic_fetch_add_explicit(&finished, 1, memory_order_release);
    return NULL;
}
static int benchmark(void) {
    memset(&S,0,sizeof(S)); memset(&VS,0,sizeof(VS));
    if (lock_type == L_SERIAL) {
        struct rusage before, after;
        getrusage(RUSAGE_SELF, &before);
        double t0=now_sec();
        for(uint64_t i=0;i<total_iters;i++) shared_work(&S,private_work(i,W),C);
        double elapsed=now_sec()-t0;
        getrusage(RUSAGE_SELF,&after);
        uint64_t sum=0; for(int j=0;j<NBUCKETS;j++)sum+=S.hist[j];
        printf("RESULT mode=bench lock=serial N=1 W=%d C=%d iters=%" PRIu64 " time_s=%.9f total=%" PRIu64 " hist_sum=%" PRIu64 " max_score=%" PRIu64 " ok=1 ops_min=%" PRIu64 " ops_max=%" PRIu64 " csw=%lld task_clock_ms=%.5f\n",
          W,C,total_iters,elapsed,S.total,sum,S.max_score,total_iters,total_iters,csw(&after)-csw(&before),cpu_ms(&after)-cpu_ms(&before));
        prevent_elision+=S.max_score;
        return 0;
    }
    pthread_t *threads=calloc((size_t)N,sizeof(*threads));
    thread_arg *args=calloc((size_t)N,sizeof(*args));
    if(!threads || !args) abort();
    locks_init();
    pthread_barrier_init(&ready_barrier,NULL,(unsigned)N+1);
    atomic_store(&go_signal,false); atomic_store(&finished,0);
    for(int i=0;i<N;i++) {
        args[i]=(thread_arg){.tid=i,.cpu=-1,.count=0};
        if(pthread_create(&threads[i],NULL,worker_main,&args[i])) abort();
    }
    pthread_barrier_wait(&ready_barrier);
    struct rusage before,after;
    getrusage(RUSAGE_SELF,&before);
    double t0=now_sec();
    atomic_store_explicit(&go_signal,true,memory_order_release);
    /* Join releases the coordinating thread's CPU; do not steal a worker core
       by busy-spinning on a finish counter under constrained CPU quota. */
    for(int i=0;i<N;i++) pthread_join(threads[i],NULL);
    double elapsed=now_sec()-t0;
    getrusage(RUSAGE_SELF,&after);
    uint64_t ops_min=UINT64_MAX,ops_max=0;
    for(int i=0;i<N;i++) {
        if(args[i].count<ops_min)ops_min=args[i].count;
        if(args[i].count>ops_max)ops_max=args[i].count;
    }
    /* Correctness reference outside timer. */
    shared_t ref={0};
    for(uint64_t i=0;i<total_iters;i++)shared_work(&ref,private_work(i,W),C);
    bool ok=true;
    if(lock_type==L_NONE) {
        if(VS.total != ref.total || VS.max_score!=ref.max_score)ok=false;
        for(int i=0;i<NBUCKETS;i++) if(VS.hist[i]!=ref.hist[i])ok=false;
    } else ok = memcmp(&S,&ref,sizeof(S))==0;
    uint64_t total=(lock_type==L_NONE)?VS.total:S.total;
    uint64_t hist_sum=0;
    for(int i=0;i<NBUCKETS;i++) hist_sum+=(lock_type==L_NONE)?VS.hist[i]:S.hist[i];
    printf("RESULT mode=bench lock=%s N=%d W=%d C=%d iters=%" PRIu64 " time_s=%.9f total=%" PRIu64 " hist_sum=%" PRIu64 " expected_total=%" PRIu64 " expected_hist=%" PRIu64 " max_score=%" PRIu64 " ok=%d ops_min=%" PRIu64 " ops_max=%" PRIu64 " csw=%lld task_clock_ms=%.5f\n",
        lock_type==L_NONE?"nolock":lock_type==L_TAS?"tas":lock_type==L_TTAS?"ttas":lock_type==L_BACKOFF?"backoff":lock_type==L_TICKET?"ticket":"mutex",
        N,W,C,total_iters,elapsed,total,hist_sum,ref.total,ref.total*(uint64_t)C,
        (lock_type==L_NONE)?VS.max_score:S.max_score,ok,ops_min,ops_max,
        csw(&after)-csw(&before),cpu_ms(&after)-cpu_ms(&before));
    free(threads);free(args);pthread_barrier_destroy(&ready_barrier);
    pthread_mutex_destroy(&L.mutex);
    return (!ok && lock_type!=L_NONE)?1:0;
}
static int calibration(int count) {
    volatile uint64_t sum=0;
    shared_t t={0};
    /* Warm up functions and memory. */
    for(int i=0;i<10000;i++){ uint64_t h=private_work((uint64_t)i,W); shared_work(&t,h,C); sum^=h; }
    memset(&t,0,sizeof(t));
    double t0=now_sec();
    for(int i=0;i<count;i++)sum ^= private_work((uint64_t)i,W);
    double pw=now_sec()-t0;
    t0=now_sec();
    for(int i=0;i<count;i++)shared_work(&t,(uint64_t)i*0x9E3779B97F4A7C15ULL,C);
    double sc=now_sec()-t0;
    prevent_elision^=sum^t.total;
    printf("RESULT mode=calibrate W=%d C=%d count=%d private_s=%.9f shared_s=%.9f F_measured=%.7f\n",W,C,count,pw,sc,sc/(pw+sc));
    return 0;
}
/* Each thread increments a shared counter, protected by one of three Peterson variants.
   Plain and volatile are intentionally data-racy, only for teaching. */
static int flag_plain[2],last_plain;
static volatile int flag_volatile[2],last_volatile;
static atomic_int flag_atomic[2],last_atomic;
static pthread_barrier_t pet_barrier;
typedef struct {int id,variant;uint64_t iterations;} pet_arg;
static void *pet_worker(void *ptr) {
    pet_arg *a=ptr; int me=a->id, other=1-me;
    pthread_barrier_wait(&pet_barrier);
    for(uint64_t i=0;i<a->iterations;i++) {
        if(a->variant==0) {
            flag_plain[me]=1; last_plain=me;
            while(flag_plain[other] && last_plain==me) SPIN_HINT();
        } else if(a->variant==1) {
            flag_volatile[me]=1; last_volatile=me;
            while(flag_volatile[other] && last_volatile==me) SPIN_HINT();
        } else {
            atomic_store_explicit(&flag_atomic[me],1,memory_order_seq_cst);
            atomic_store_explicit(&last_atomic,me,memory_order_seq_cst);
            while(atomic_load_explicit(&flag_atomic[other],memory_order_seq_cst) &&
                  atomic_load_explicit(&last_atomic,memory_order_seq_cst)==me) SPIN_HINT();
        }
        S.total++;
        if(a->variant==0)flag_plain[me]=0;
        else if(a->variant==1)flag_volatile[me]=0;
        else atomic_store_explicit(&flag_atomic[me],0,memory_order_seq_cst);
    }
    return NULL;
}
static int peterson(int variant,uint64_t count) {
    flag_plain[0]=flag_plain[1]=last_plain=0;
    flag_volatile[0]=flag_volatile[1]=last_volatile=0;
    atomic_init(&flag_atomic[0],0);atomic_init(&flag_atomic[1],0);atomic_init(&last_atomic,0);
    S.total=0;pthread_t tids[2];pet_arg a[2];
    pthread_barrier_init(&pet_barrier,NULL,2);
    double t0=now_sec();
    for(int i=0;i<2;i++) {a[i]=(pet_arg){i,variant,count};pthread_create(&tids[i],NULL,pet_worker,&a[i]);}
    for(int i=0;i<2;i++)pthread_join(tids[i],NULL);
    double sec=now_sec()-t0;
    pthread_barrier_destroy(&pet_barrier);
    printf("RESULT mode=peterson variant=%s iterations=%" PRIu64 " expected=%" PRIu64 " actual=%" PRIu64 " ok=%d time_s=%.9f\n",
      variant==0?"plain":variant==1?"volatile":"seq_cst",count,2*count,S.total,S.total==2*count,sec);
    return S.total==2*count?0:1;
}
static atomic_bool fair_stop;
static shared_t fair_shared;
static atomic_int fair_previous;
static atomic_uint_fast64_t handoff_transitions;
static void *fair_worker(void *ptr) {
    thread_arg *a=ptr;sync_start(a);
    while(!atomic_load_explicit(&fair_stop,memory_order_relaxed)) {
        lock_take(lock_type);
        if (C == 0) fair_shared.total++;  /* true one-increment handoff CS */
        else shared_work(&fair_shared,(uint64_t)a->tid+12345,C);
        if(atomic_exchange_explicit(&fair_previous,a->tid,memory_order_relaxed)!=a->tid)
            atomic_fetch_add_explicit(&handoff_transitions,1,memory_order_relaxed);
        lock_drop(lock_type);
        ++a->count;
    }
    a->observed_end=sched_getcpu();
    return NULL;
}
static int fairness(double seconds,int cpu0,int cpu1) {
    memset(&fair_shared,0,sizeof(fair_shared));
    locks_init(); atomic_store(&fair_stop,false);
    atomic_store(&fair_previous,-1);atomic_store(&handoff_transitions,0);
    pthread_barrier_init(&ready_barrier,NULL,(unsigned)N+1);
    atomic_store(&go_signal,false);
    pthread_t *threads=calloc((size_t)N,sizeof(*threads));
    thread_arg *args=calloc((size_t)N,sizeof(*args));
    for(int i=0;i<N;i++){
        int cpu=(N==2 && cpu0>=0)?(i==0?cpu0:cpu1):-1;
        args[i]=(thread_arg){.tid=i,.cpu=cpu,.count=0};
        pthread_create(&threads[i],NULL,fair_worker,&args[i]);
    }
    pthread_barrier_wait(&ready_barrier);
    struct rusage before,after; getrusage(RUSAGE_SELF,&before);
    double t0=now_sec(); atomic_store_explicit(&go_signal,true,memory_order_release);
    struct timespec sl={.tv_sec=(time_t)seconds,.tv_nsec=(long)((seconds-(time_t)seconds)*1e9)};
    nanosleep(&sl,NULL);
    atomic_store_explicit(&fair_stop,true,memory_order_release);
    for(int i=0;i<N;i++)pthread_join(threads[i],NULL);
    double elapsed=now_sec()-t0;
    getrusage(RUSAGE_SELF,&after);
    uint64_t min=UINT64_MAX,max=0,sum=0;
    long double sumsq=0;
    for(int i=0;i<N;i++) {
        uint64_t x=args[i].count;
        if(x < min) min = x;
        if(x > max) max = x;
        sum += x;
        sumsq += (long double)x*x;
    }
    long double jain=(sum>0)?(long double)sum*sum/((long double)N*sumsq):0;
    printf("RESULT mode=%s lock=%s N=%d C=%d time_s=%.9f total=%" PRIu64 " min=%" PRIu64 " max=%" PRIu64 " ratio=%.9Lf jain=%.9Lf transitions=%" PRIuFAST64 " csw=%lld task_clock_ms=%.5f cpu0=%d cpu1=%d observed_cpu0=%d observed_cpu1=%d observed_end0=%d observed_end1=%d counts=",
       cpu0!=-2?"fair":"fair",lock_type==L_TAS?"tas":lock_type==L_TTAS?"ttas":lock_type==L_BACKOFF?"backoff":lock_type==L_TICKET?"ticket":"mutex",
       N,C,elapsed,sum,min,max,min?(long double)max/min:INFINITY,jain,atomic_load(&handoff_transitions),csw(&after)-csw(&before),cpu_ms(&after)-cpu_ms(&before),cpu0,cpu1,args[0].observed_start,N>1?args[1].observed_start:-1,args[0].observed_end,N>1?args[1].observed_end:-1);
    for(int i=0;i<N;i++)printf("%s%" PRIu64,i?",":"",args[i].count);
    printf("\n");
    free(threads);free(args);pthread_barrier_destroy(&ready_barrier);
    pthread_mutex_destroy(&L.mutex);return 0;
}
static volatile uint64_t *false_counters;
static size_t counter_stride;
static void *false_worker(void *ptr) {
    thread_arg *a=ptr;sync_start(a);
    volatile uint64_t *p=false_counters+(size_t)a->tid*counter_stride;
    for(uint64_t i=0;i<total_iters;i++)(*p)++;
    atomic_fetch_add_explicit(&finished,1,memory_order_release);
    return NULL;
}
static int false_sharing(int padded) {
    long line=sysconf(_SC_LEVEL1_DCACHE_LINESIZE);
    if(line<=0)line=64;
    counter_stride=padded?(size_t)line/sizeof(uint64_t):1;
    if(counter_stride<1)counter_stride=1;
    void *mem=NULL;
    if(posix_memalign(&mem,(size_t)line,(size_t)N*counter_stride*sizeof(uint64_t)))abort();
    memset(mem,0,(size_t)N*counter_stride*sizeof(uint64_t));
    false_counters=(volatile uint64_t*)mem;
    pthread_t *threads=calloc((size_t)N,sizeof(*threads));
    thread_arg *args=calloc((size_t)N,sizeof(*args));
    pthread_barrier_init(&ready_barrier,NULL,(unsigned)N+1);
    atomic_store(&go_signal,false);atomic_store(&finished,0);
    for(int i=0;i<N;i++) {args[i]=(thread_arg){.tid=i,.cpu=-1};pthread_create(&threads[i],NULL,false_worker,&args[i]);}
    pthread_barrier_wait(&ready_barrier);
    struct rusage before,after;getrusage(RUSAGE_SELF,&before);
    double t0=now_sec();atomic_store(&go_signal,true);
    for(int i=0;i<N;i++)pthread_join(threads[i],NULL);
    double t=now_sec()-t0;getrusage(RUSAGE_SELF,&after);
    int ok=1; for(int i=0;i<N;i++)if(false_counters[(size_t)i*counter_stride]!=total_iters)ok=0;
    printf("RESULT mode=false_sharing placement=%s N=%d iterations_per_thread=%" PRIu64 " time_s=%.9f line_bytes=%ld csw=%lld task_clock_ms=%.5f ok=%d\n",
      padded?"padded":"packed",N,total_iters,t,line,csw(&after)-csw(&before),cpu_ms(&after)-cpu_ms(&before),ok);
    free(threads);free(args);free(mem);pthread_barrier_destroy(&ready_barrier);
    return !ok;
}
int main(int argc,char **argv) {
    const char *mode="bench", *lk="tas",*variant="plain";
    N=2;W=1;C=64;total_iters=200000;int count=150000,padded=0, cpu0=-1,cpu1=-1;
    double secs=1;
    for(int i=1;i<argc;i++) {
        if(i+1>=argc){fprintf(stderr,"missing value for %s\n",argv[i]);return 2;}
        const char *key=argv[i],*val=argv[++i];
        if(!strcmp(key,"--mode"))mode=val;
        else if(!strcmp(key,"--lock"))lk=val;
        else if(!strcmp(key,"--threads"))N=atoi(val);
        else if(!strcmp(key,"--W"))W=atoi(val);
        else if(!strcmp(key,"--C"))C=atoi(val);
        else if(!strcmp(key,"--iters"))total_iters=strtoull(val,NULL,10);
        else if(!strcmp(key,"--count"))count=atoi(val);
        else if(!strcmp(key,"--variant"))variant=val;
        else if(!strcmp(key,"--seconds"))secs=atof(val);
        else if(!strcmp(key,"--padded"))padded=atoi(val);
        else if(!strcmp(key,"--cpu0"))cpu0=atoi(val);
        else if(!strcmp(key,"--cpu1"))cpu1=atoi(val);
        else {fprintf(stderr,"Unknown option %s\n",key);return 2;}
    }
    if(N<1||N>MAX_THREADS||W<0||C<0||total_iters<1){fprintf(stderr,"bad arguments\n");return 2;}
    lock_type=parse_lock(lk);
    if(!strcmp(mode,"bench"))return benchmark();
    if(!strcmp(mode,"calibrate"))return calibration(count);
    if(!strcmp(mode,"peterson"))return peterson(!strcmp(variant,"plain")?0:!strcmp(variant,"volatile")?1:2,total_iters);
    if(!strcmp(mode,"fair") || !strcmp(mode,"handoff"))return fairness(secs,cpu0,cpu1);
    if(!strcmp(mode,"false_sharing"))return false_sharing(padded);
    fprintf(stderr,"Unknown mode %s\n",mode);return 2;
}
