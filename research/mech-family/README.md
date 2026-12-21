# MECH family study — the 1439#/2310 family and untapped sisters (2026-12-20)

Context: 11 of the 15 merit-40+ gaps in the official list are k*1439#/2310 (mvojvoda, 2026, ~611 digits).
Neighbouring primorials P=1447..1800 have almost no entries (mostly <20 records each).

Model scan (family_scan.cpp, zero-anchor phase scan, sieve 1e4, PRP cost ~digits^2.8 measured):
F40 per PRP-ms is a smooth surface; best d=2310 phases differ by only ~±7% across P=1300..1800.
1439 ranks 16/67 — the model does not see anything special about 1439 itself.
Local 150 CPU-s v8 runs (F40 per CPU-hour): 503/210 2.4–2.8e-6; 1439/2310 1.1e-6 (zd 1e5) -> 1.9e-6 (zd 1e7).

Caveat: the record list shows a 30->40 ratio of ~1% for 1439/2310 vs ~0.05% modeled. Likely inflated by
tail-targeted pruning/submission, but it is the one place the model may be too thin.

Pairs (45 CPU-min per lane, zd=zv=1e7, Q=1, tailguard 30/40):
0: 1439/2310 ph317 vs 1447/2310 ph169 (untapped sister)
1: 1301/2310 ph523 (model-best large P) vs 503/210 ph151 control
Judge on observed 20+/25+ counts and modeled F40/s — 45 minutes cannot resolve 40+ directly.
