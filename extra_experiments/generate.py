"""Generate diagnostic variants from the archived source, never edit it."""
from pathlib import Path

def generate(src, out):
    base=src.read_text(); out.mkdir(parents=True,exist_ok=True)
    def replace(s,a,b):
        if s.count(a)!=1: raise ValueError(f'Expected exactly one source match: {a!r}')
        return s.replace(a,b)
    def save(n,s): (out/(n+'.c')).write_text(s)
    # E1: atomic total only, other fields intentionally racy; use a separate defined split-RMW model below.
    s=replace(base,'volatile uint64_t total;','_Atomic uint64_t total;')
    a=s.index('static __attribute__((noinline)) void shared_work_volatile'); b=s.index('static double now_sec',a)
    s=s[:a]+replace(s[a:b],'S->total++;','atomic_fetch_add_explicit(&S->total,1,memory_order_relaxed);')+s[b:]
    s=replace(s,'memset(&VS,0,sizeof(VS));','memset(&VS,0,sizeof(VS)); atomic_init(&VS.total,0);')
    save('atomic_total',s)
    save('fence',replace(base,'last_volatile=me;','last_volatile=me; __asm__ volatile("mfence" ::: "memory");'))
    # E3: release store alternative; only owner updates serving.
    store=replace(base,'atomic_fetch_add_explicit(&L.serving, 1, memory_order_release);','atomic_store_explicit(&L.serving, atomic_load_explicit(&L.serving,memory_order_relaxed)+1, memory_order_release);')
    save('ticket_store',store)
    cost='''\nstatic int lock_cost(void) {
    volatile uint64_t checksum=0; locks_init();
    double t=now_sec();
    for(uint64_t i=0;i<total_iters;i++){lock_take(lock_type); checksum++; lock_drop(lock_type);}
    double elapsed=now_sec()-t;
    printf("RESULT mode=cost iters=%" PRIu64 " time_s=%.9f ns_pair=%.4f checksum=%" PRIu64 "\\n",total_iters,elapsed,elapsed*1e9/total_iters,checksum);
    pthread_mutex_destroy(&L.mutex); return checksum!=total_iters;
}
'''
    for name,source in [('cost',base),('cost_store',store)]:
        s=replace(source,'int main(int argc,char **argv)',cost+'\nint main(int argc,char **argv)')
        save(name,replace(s,'if(!strcmp(mode,"bench"))','if(!strcmp(mode,"cost"))return lock_cost();\n    if(!strcmp(mode,"bench"))'))
    # E4 retry instrumentation; E6/E7 bounded sample trace; no output inside critical section.
    defs='''
static _Thread_local uint64_t retry_count, delay_count, max_streak, local_seq;
static _Thread_local unsigned reserved_ticket;
static _Thread_local uint64_t trace_n;
#define TRACE_MAX 4096
struct sample { double requested, acquired, releasing, prev_release; int tid, previous; unsigned ticket, serving; };
static _Thread_local struct sample samples[TRACE_MAX];
static unsigned streak;
static double previous_release;
'''
    s=replace(base,'static inline void lock_take(lock_id type)',defs+'\nstatic inline void lock_take(lock_id type)')
    s=replace(s,'while (atomic_flag_test_and_set_explicit(&L.tas, memory_order_acquire)) SPIN_HINT();','while (atomic_flag_test_and_set_explicit(&L.tas, memory_order_acquire)) {retry_count++; SPIN_HINT();}')
    s=replace(s,'if (type == L_BACKOFF) {','retry_count++;\n            if (type == L_BACKOFF) {\n                delay_count += delay;')
    s=replace(s,'while (atomic_load_explicit(&L.serving, memory_order_acquire) != ticket) SPIN_HINT();','reserved_ticket=ticket;\n        while (atomic_load_explicit(&L.serving, memory_order_acquire) != ticket) SPIN_HINT();')
    a=s.index('static void *fair_worker'); b=s.index('static int fairness',a)
    fair=s[a:b]
    fair=replace(fair,'lock_take(lock_type);','''int sample = TRACE_ENABLED && trace_n < TRACE_MAX && ((local_seq++ & 127)==0);
        double request=sample?now_sec():0;
        lock_take(lock_type);
        double acquired=sample?now_sec():0;
        int previous=atomic_load_explicit(&fair_previous,memory_order_relaxed);
        if(previous==a->tid) streak++; else streak=1;
        if(streak>max_streak) max_streak=streak;
        if(HOLDER_DELAY && ((a->count & 1023)==0)) {struct timespec d={0,1000000}; nanosleep(&d,NULL);}''')
    fair=replace(fair,'lock_drop(lock_type);','''if(sample) samples[trace_n++]=(struct sample){request,acquired,now_sec(),previous_release,(int)gettid(),previous,reserved_ticket,atomic_load_explicit(&L.serving,memory_order_relaxed)};
        if(TRACE_ENABLED) previous_release=now_sec();
        lock_drop(lock_type);''')
    fair=replace(fair,'return NULL;','''flockfile(stdout);
    printf("TRACE_SUMMARY tid=%d os_tid=%d count=%" PRIu64 " retries=%" PRIu64 " delay_spins=%" PRIu64 " max_streak=%" PRIu64 " samples=%" PRIu64 "\\n",a->tid,(int)gettid(),a->count,retry_count,delay_count,max_streak,trace_n);
    for(uint64_t i=0;i<trace_n;i++) {struct sample *p=&samples[i]; printf("TRACE tid=%d requested=%.9f acquired=%.9f releasing=%.9f prev_release=%.9f previous=%d ticket=%u serving=%u\\n",p->tid,p->requested,p->acquired,p->releasing,p->prev_release,p->previous,p->ticket,p->serving);}
    funlockfile(stdout); return NULL;''')
    s=s[:a]+fair+s[b:]
    for name,cap,trace,delay in [('fair_trace',1024,0,0),('fair_cap16',16,0,0),('fair_cap256',256,0,0),('sample_trace',1024,1,0),('holder_delay',1024,0,1)]:
        v=replace(s,'if (delay < 1024) delay *= 2;',f'if (delay < {cap}) delay *= 2;')
        save(name,f'#define TRACE_ENABLED {trace}\n#define HOLDER_DELAY {delay}\n'+v)
    # E5 explicit per-worker pinning and observed CPU IDs, original timing loop.
    s=replace(base,'static int benchmark(void)','static int benchmark(int cpu0,int cpu1)')
    s=replace(s,'.tid=i,.cpu=-1,.count=0','.tid=i,.cpu=(N==2 && cpu0>=0)?(i==0?cpu0:cpu1):-1,.count=0')
    a=s.index('static void *worker_main'); b=s.index('static int benchmark',a)
    s=s[:a]+replace(s[a:b],'return NULL;','a->observed_end=sched_getcpu(); return NULL;')+s[b:]
    s=replace(s,'/* Correctness reference outside timer. */','for(int i=0;i<N;i++) printf("AFFINITY tid=%d requested=%d start=%d end=%d\\n",i,args[i].cpu,args[i].observed_start,args[i].observed_end);\n    /* Correctness reference outside timer. */')
    save('pinned',replace(s,'return benchmark();','return benchmark(cpu0,cpu1);'))
    # E6 eliminate handoff bookkeeping; output transition field is intentionally zero.
    save('no_bookkeeping',replace(base,'if(atomic_exchange_explicit(&fair_previous,a->tid,memory_order_relaxed)!=a->tid)\n            atomic_fetch_add_explicit(&handoff_transitions,1,memory_order_relaxed);','/* diagnostic: no handoff bookkeeping */'))
    # E11 exact runtime layout, before any timed work.
    layout='''
#define SHOW(x) printf("LAYOUT %s addr=%p line=%" PRIuPTR " offset=%" PRIuPTR "\\n",#x,(void*)&(x),(uintptr_t)&(x)/(uintptr_t)line,(uintptr_t)&(x)%(uintptr_t)line)
    long line=sysconf(_SC_LEVEL1_DCACHE_LINESIZE); if(line<=0)line=64;
    printf("line_bytes=%ld\\n",line); SHOW(S.hist[0]);SHOW(S.hist[63]);SHOW(S.total);SHOW(S.max_score);SHOW(L.tas);SHOW(L.ttas);SHOW(L.next_ticket);SHOW(L.serving);SHOW(L.mutex);
'''
    save('layout',replace(base,'lock_type=parse_lock(lk);',layout+'\n    lock_type=parse_lock(lk);'))

    save('aligned_lock',replace(base,'static all_locks L;','static _Alignas(64) all_locks L;'))
