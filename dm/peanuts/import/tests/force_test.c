// force_test: Force Build (nximport_write_nup_take_force, the app's best-effort import) keeps a dump whose integrity checks fail — the bytes are
// imported as they are — and names the mismatch in the sidecar report beside the .nup; without force the same dump stops the build, as before. The
// dumps are the fixture's (nsp_fixture.h, made-up keys, nothing of a real console or game): a healthy base+update pair, and the same pair with a
// damaged RomFS hash level (fx_ivfc_slack: the IVFC levels do not match the data, so nx_sec_verify refuses the base) — the shape a file takes when its
// bytes changed after the dump (a repack site's file), which emulators play and the checks name.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "nximport.h"
#include "nsp_fixture.h"

static int fails, checks;
#define CHECK(c, ...) do { checks++; if (!(c)) { fails++; printf("  FAIL "); } else printf("  ok   "); printf(__VA_ARGS__); printf("\n"); } while (0)

static const uint64_t TID = 0x0100BBBB0000B000ull;

static uint8_t *slurp(const char *p, size_t *n) {
    FILE *f = fopen(p, "rb"); if (!f) return NULL;
    fseek(f, 0, SEEK_END); long m = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *b = malloc((size_t)m + 1);
    if (!b || fread(b, 1, (size_t)m, f) != (size_t)m) { free(b); fclose(f); return NULL; }
    fclose(f); *n = (size_t)m; b[m] = 0; return b;
}
// verify_test's helpers, the few this needs: a byte inverted in a dump, and where a title's content NCA lies in it
static void flip(const char *p, uint64_t at) { size_t n; uint8_t *b = slurp(p, &n); if (!b || at >= n) abort(); b[at] ^= 0xFF; fx_write(p, b, n); free(b); }
typedef struct Loc { NxContainer c; NxNca n; const NxEntry *e; } Loc;
static void locate(const char *path, Loc *l) {
    NxTitle *ts = NULL; int nt = 0; char nm[48];
    memset(l, 0, sizeof *l);
    if (nx_container_open(&l->c, path) || nx_container_titles(&l->c, &ts, &nt) || !nt) abort();
    snprintf(nm, sizeof nm, "%s.nca", ts[0].program[0] ? ts[0].program : ts[0].data);
    if (!(l->e = nx_container_find(&l->c, nm)) || nx_nca_open(&l->n, &l->c, l->e)) abort();
    free(ts);
}
static void unlocate(Loc *l) { nx_nca_close(&l->n); nx_container_close(&l->c); }

int main(void) {
    char dir[80], keys[120], nup[160], rep[200];
    char tmpl[] = "/tmp/force_test_XXXXXX";
    if (!mkdtemp(tmpl)) { perror("mkdtemp"); return 2; }
    snprintf(dir, sizeof dir, "%s", tmpl);
    snprintf(keys, sizeof keys, "%s/prod.keys", dir);
    FxKeys k; fx_keys_make(&k, keys);
    if (nximport_keys(keys)) { printf("the fixture's keys do not load: %s\n", nximport_last_error()); return 2; }
    const char *tid = "0100bbbb0000b000";
    // 1 a healthy pair: both modes build, and force's report keeps nothing against a check
    FxGame g; fx_game(&k, dir, "ok", TID, 0, 0, &g);
    const char *in[2] = { g.base, g.upd };
    snprintf(nup, sizeof nup, "%s/ok.nup", dir);
    CHECK(!nximport_write_nup(nup, in, 2, tid, NULL, NULL), "without force a healthy pair builds (%s)", nximport_last_error());
    snprintf(nup, sizeof nup, "%s/ok-force.nup", dir);
    CHECK(!nximport_write_nup_take_force(nup, in, 2, tid, NULL, NULL, NULL), "with force a healthy pair builds too (%s)", nximport_last_error());
    snprintf(rep, sizeof rep, "%s.force-report.txt", nup);
    FILE *r = fopen(rep, "rb"); CHECK(r, "force leaves a report beside the .nup");
    if (r) { char b[8192]; size_t n = fread(b, 1, sizeof b - 1, r); b[n] = 0; fclose(r);
        CHECK(!strstr(b, "KEPT DESPITE INTEGRITY MISMATCH"), "a healthy file keeps nothing against a check"); }
    // 2 the same pair with its update's container entry shorter than the NCA its CNMT records (entry 0's size at 0x18 of the PFS0) — the shape a file
    // takes when its bytes changed after the dump (a repack site's file). Without force the build stops; with force the bytes are kept and named.
    FxGame dmg; fx_game(&k, dir, "dmg", TID, 0, 0, &dmg);
    { size_t n; uint8_t *f = slurp(dmg.upd, &n); if (!f || n < 0x20) abort(); uint64_t s; memcpy(&s, f + 0x18, 8); s -= 0x200; memcpy(f + 0x18, &s, 8); fx_write(dmg.upd, f, n); free(f); }
    const char *in2[2] = { dmg.base, dmg.upd };
    snprintf(nup, sizeof nup, "%s/dmg.nup", dir);
    CHECK(nximport_write_nup(nup, in2, 2, tid, NULL, NULL) != 0, "without force a damaged dump stops the build, as before");
    snprintf(nup, sizeof nup, "%s/dmg-force.nup", dir);
    CHECK(!nximport_write_nup_take_force(nup, in2, 2, tid, NULL, NULL, NULL), "with force the same dump builds anyway (%s)", nximport_last_error());
    snprintf(rep, sizeof rep, "%s.force-report.txt", nup);
    r = fopen(rep, "rb"); CHECK(r, "force leaves a report beside the .nup");
    if (r) { char b[16384]; size_t n = fread(b, 1, sizeof b - 1, r); b[n] = 0; fclose(r);
        CHECK(strstr(b, "KEPT DESPITE INTEGRITY MISMATCH"), "the report names what was kept despite a check failing");
        CHECK(strstr(b, "dmg"), "the report names the file"); }
    // 3 the same pair with a byte flipped in the base's RomFS data (a repack site's file: the bytes changed after the dump, the emulator plays them):
    // without force the build stops naming the base; with force it builds and names the mismatch
    FxGame fl; fx_game(&k, dir, "flip", TID + 1, 0, 0, &fl);
    { Loc l; locate(fl.base, &l); int ro = nx_nca_find_section(&l.n, NX_FS_ROMFS);
      if (ro < 0) abort();
      flip(fl.base, l.e->off + l.n.sec[ro].off + FX_HASH + 4096);   // a byte of the RomFS data, past its own hash layers
      unlocate(&l); }
    const char *tid3 = "0100bbbb0000b001", *in3[2] = { fl.base, fl.upd };
    snprintf(nup, sizeof nup, "%s/flip.nup", dir);
    CHECK(nximport_write_nup(nup, in3, 2, tid3, NULL, NULL) != 0, "without force a flipped-byte dump stops the build");
    snprintf(nup, sizeof nup, "%s/flip-force.nup", dir);
    int rc3 = nximport_write_nup_take_force(nup, in3, 2, tid3, NULL, NULL, NULL);
    CHECK(rc3 == 0, "with force the same dump builds anyway (%s)", rc3 ? nximport_last_error() : "");
    snprintf(rep, sizeof rep, "%s.force-report.txt", nup);
    r = fopen(rep, "rb"); CHECK(r, "force leaves a report beside the .nup");
    if (r) { char b[16384]; size_t n = fread(b, 1, sizeof b - 1, r); b[n] = 0; fclose(r);
        CHECK(strstr(b, "KEPT DESPITE INTEGRITY MISMATCH"), "the report names what was kept despite a check failing"); }
    printf("%s: %d checks, %d failures\n", fails ? "FAIL" : "ok", checks, fails);
    return fails ? 1 : 0;
}