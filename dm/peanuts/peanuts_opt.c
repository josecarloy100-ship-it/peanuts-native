// PEANUTS: the switches of peanuts_opt.h. Reads are lock-free (one relaxed atomic per option); initialization is once, from the first caller
#include "peanuts_opt.h"
#include <ctype.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>

static const char *const k_name[PN_OPT_COUNT] = {
#define X(id, name, def, doc) name,
    PN_OPT_LIST(X)
#undef X
};
static const char *const k_doc[PN_OPT_COUNT] = {
#define X(id, name, def, doc) doc,
    PN_OPT_LIST(X)
#undef X
};
static const int k_def[PN_OPT_COUNT] = {
#define X(id, name, def, doc) def,
    PN_OPT_LIST(X)
#undef X
};

static _Atomic int g_on[PN_OPT_COUNT];
static _Atomic int g_state;   // 0 not read yet, 1 being read, 2 ready

static int find(const char *s, size_t n) {
    for (int i = 0; i < PN_OPT_COUNT; i++)
        if (strlen(k_name[i]) == n && strncmp(k_name[i], s, n) == 0) return i;
    return -1;
}

static void set_all(int on) { for (int i = 0; i < PN_OPT_COUNT; i++) atomic_store_explicit(&g_on[i], on, memory_order_relaxed); }

static int parse(const char *spec) {
    for (int i = 0; i < PN_OPT_COUNT; i++) atomic_store_explicit(&g_on[i], k_def[i], memory_order_relaxed);
    int unknown = 0;
    const char *p = spec ? spec : "";
    while (*p) {
        while (*p && (*p == ',' || *p == ';' || isspace((unsigned char)*p))) p++;
        const char *b = p;
        while (*p && *p != ',' && *p != ';' && !isspace((unsigned char)*p)) p++;
        size_t n = (size_t)(p - b);
        if (!n) continue;
        int on = 1;
        if (*b == '-' || *b == '!') { on = 0; b++; n--; if (!n) { unknown++; continue; } }
        if (n == 3 && !strncmp(b, "all", 3)) { set_all(on); continue; }
        if (n == 4 && !strncmp(b, "none", 4)) { set_all(0); continue; }
        if (n == 7 && !strncmp(b, "default", 7)) { for (int i = 0; i < PN_OPT_COUNT; i++) atomic_store_explicit(&g_on[i], k_def[i], memory_order_relaxed); continue; }
        int i = find(b, n);
        if (i < 0) { unknown++; continue; }
        atomic_store_explicit(&g_on[i], on, memory_order_relaxed);
    }
    return unknown;
}

int pn_opt_init(const char *spec) {
    atomic_store_explicit(&g_state, 1, memory_order_relaxed);
    int u = parse(spec ? spec : getenv("PN_OPTS"));
    atomic_store_explicit(&g_state, 2, memory_order_release);
    return u;
}

static void ensure(void) {
    int s = atomic_load_explicit(&g_state, memory_order_acquire);
    if (s == 2) return;
    int zero = 0;
    if (atomic_compare_exchange_strong(&g_state, &zero, 1)) { parse(getenv("PN_OPTS")); atomic_store_explicit(&g_state, 2, memory_order_release); return; }
    while (atomic_load_explicit(&g_state, memory_order_acquire) != 2) { }   // another thread is reading the environment: a few microseconds
}

int pn_opt_enabled(pn_opt_id id) {
    if ((int)id < 0 || (int)id >= PN_OPT_COUNT) return 0;
    ensure();
    return atomic_load_explicit(&g_on[id], memory_order_relaxed);
}

int pn_opt_set(const char *name, int on) {
    if (!name) return -1;
    int i = find(name, strlen(name));
    if (i < 0) return -1;
    ensure();
    atomic_store_explicit(&g_on[i], on ? 1 : 0, memory_order_relaxed);
    return 0;
}

const char *pn_opt_name(int i) { return i >= 0 && i < PN_OPT_COUNT ? k_name[i] : NULL; }
const char *pn_opt_doc(int i) { return i >= 0 && i < PN_OPT_COUNT ? k_doc[i] : NULL; }
int pn_opt_default(int i) { return i >= 0 && i < PN_OPT_COUNT ? k_def[i] : 0; }

// PEANUTS (idea 17): Bionic's allocator keeps per-thread arenas and (since Android 11) releases freed memory with MADV_FREE,
// so the kernel counts it as used until real pressure arrives. For a game whose host allocates megabytes of staging and
// throws it away, that keeps RSS high for no reason. Three knobs, all behind ALLOC_TUNE (PN_OPTS=alloc_tune):
//   M_ARENA_MAX 2        at most two arenas instead of one per thread, less reserved and less duplicated metadata
//   M_PURGE 0            purge on the next free instead of deferring (the default defers to a background thread)
//   M_MADV_FREE off      release with MADV_DONTNEED: the pages go at once and read back zeroed
// The newer Bionic headers (NDK r27+/r28, the scudo allocator) no longer declare M_ARENA_MAX or M_MADV_FREE, so each of the two calls
// compiles only where its constant exists in <malloc.h>; M_PURGE is declared everywhere this builds (Bionic API 26+, glibc).
#include <stdio.h>
#if defined(__ANDROID__)
#include <malloc.h>
#endif

int pn_alloc_tune(void) {
#if defined(__ANDROID__)
    if (!pn_opt_enabled(PN_OPT_ALLOC_TUNE)) return 0;
    int changed = 0;
#ifdef M_ARENA_MAX
    if (mallopt(M_ARENA_MAX, 2)) { changed = 1; printf("[peanuts] alloc_tune: M_ARENA_MAX=2 (two arenas, not one per thread)\n"); }
    else printf("[peanuts] alloc_tune: M_ARENA_MAX not taken by this Bionic\n");
#endif
    if (mallopt(M_PURGE, 0)) { changed = 1; printf("[peanuts] alloc_tune: M_PURGE=0 (free purges at once, no deferred purge thread)\n"); }
    else printf("[peanuts] alloc_tune: M_PURGE not taken by this Bionic\n");
#ifdef M_MADV_FREE
    if (mallopt(M_MADV_FREE, 0)) { changed = 1; printf("[peanuts] alloc_tune: MADV_FREE off (freed pages go back at once, not on pressure)\n"); }
    else printf("[peanuts] alloc_tune: M_MADV_FREE not taken by this Bionic\n");
#endif
    fflush(stdout);
    return changed;
#else
    return 0;
#endif
}
