/* Defined atomic split-load/store model, not a replay of the undefined original race. */
#define main archived_benchmark_main
#include "../src/benchmark.c"
#undef main
#define SAMPLE 4096
static atomic_uint_fast64_t total, hist[NBUCKETS], max_score;
static int split;
typedef struct { int tid; uint64_t begin[SAMPLE], end[SAMPLE], n; } sample_arg;
static uint64_t ns(void){struct timespec ts; clock_gettime(CLOCK_MONOTONIC,&ts); return (uint64_t)ts.tv_sec*1000000000ull+ts.tv_nsec;}
static void *run_worker(void *ptr){
    sample_arg *a=ptr; pthread_barrier_wait(&ready_barrier);
    while(!atomic_load_explicit(&go_signal,memory_order_acquire)) SPIN_HINT();
    for(uint64_t i=a->tid;i<total_iters;i+=N){
        uint64_t h=private_work(i,W), x=h;
        for(int k=0;k<C;k++){x=x*6364136223846793005ULL+1442695040888963407ULL; atomic_fetch_add_explicit(&hist[x>>58],1,memory_order_relaxed);}
        uint64_t oldmax=atomic_load_explicit(&max_score,memory_order_relaxed);
        while(h>oldmax && !atomic_compare_exchange_weak_explicit(&max_score,&oldmax,h,memory_order_relaxed,memory_order_relaxed)){}
        int sample=a->n<SAMPLE; uint64_t t=sample?ns():0;
        if(split){uint64_t old=atomic_load_explicit(&total,memory_order_relaxed); atomic_store_explicit(&total,old+1,memory_order_relaxed);}
        else atomic_fetch_add_explicit(&total,1,memory_order_relaxed);
        if(sample){a->begin[a->n]=t; a->end[a->n++]=ns();}
    } return NULL;
}
int main(int argc,char **argv){
    if(argc!=5) return 2;
    N=atoi(argv[1]); C=atoi(argv[2]); split=atoi(argv[3]); total_iters=strtoull(argv[4],NULL,10); W=1;
    if(N<2||N>MAX_THREADS||C<0||!total_iters) return 2;
    pthread_t *threads=calloc(N,sizeof(*threads)); sample_arg *args=calloc(N,sizeof(*args)); if(!threads||!args)abort();
    pthread_barrier_init(&ready_barrier,NULL,N+1); atomic_store(&go_signal,false);
    for(int i=0;i<N;i++){args[i].tid=i; if(pthread_create(&threads[i],NULL,run_worker,&args[i]))abort();}
    pthread_barrier_wait(&ready_barrier); double t=now_sec(); atomic_store_explicit(&go_signal,true,memory_order_release);
    for(int i=0;i<N;i++)pthread_join(threads[i],NULL);
    printf("RESULT mode=overlap N=%d C=%d split=%d expected=%" PRIu64 " total=%" PRIuFAST64 " time_s=%.9f\n",N,C,split,total_iters,atomic_load(&total),now_sec()-t);
    for(int i=0;i<N;i++)for(uint64_t j=0;j<args[i].n;j++)printf("INTERVAL tid=%d begin=%" PRIu64 " end=%" PRIu64 "\n",i,args[i].begin[j],args[i].end[j]);
    pthread_barrier_destroy(&ready_barrier); free(threads); free(args); return 0;
}
