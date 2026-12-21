/* Stack frames: locals, big frames, alloca, saved registers, tail calls. */
extern void use(void *);
extern int g(int);
void leaf_none(int *p) { *p = 1; }
int leaf_arr(int i) { volatile int a[4]; a[i] = i; return a[0]; }
void loc4(void) { int x; use(&x); }
void loc_char(void) { char x; use(&x); }
void loc100(void) { int x[25]; use(x); }
void loc_big(void) { int x[300]; use(x); }
void loc_huge(void) { int x[20000]; use(x); }
void loc_ll(void) { long long x; use(&x); }
void vla(int n) { int x[n]; use(x); }
void alloca_(int n) { use(__builtin_alloca(n)); }
int tail(int a) { return g(a + 1); }
int notail(int a) { return g(a) + 1; }
int pressure(int a, int b, int c, int d) {
  int e = g(a), f = g(b), h = g(c), i = g(d), j = g(e), k = g(f), l = g(h), m = g(i), n = g(j), o = g(k), p = g(l);
  return a + b + c + d + e + f + h + i + j + k + l + m + n + o + p + g(a * b);
}
int args_and_locals(int a, int b, int c, int d, int e, int f) { int x[3]; x[0] = e; use(x); return f + x[1]; }
/* __builtin_frame_address(0) crashes JieLi's instruction selection (segfault); left out. */
void *ret_addr(void) { return __builtin_return_address(0); }
