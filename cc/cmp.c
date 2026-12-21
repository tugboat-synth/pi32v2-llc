/* Comparisons as values, selects, and branches of every kind. */
int eq(int a, int b) { return a == b; }
int ne0(int a) { return a != 0; }
int lt(int a, int b) { return a < b; }
int ltu(unsigned a, unsigned b) { return a < b; }
int lt5(int a) { return a < 5; }
int sel(int a, int b, int c, int d) { return a < b ? c : d; }
int selu(unsigned a, unsigned b, int c) { return a >= b ? c : 7; }
int max(int a, int b) { return a > b ? a : b; }
extern void f(void);
void br_lt(int a, int b) { if (a < b) f(); }
void br_ltu(unsigned a, unsigned b) { if (a < b) f(); }
void br_gtu_k(unsigned a) { if (a > 1000) f(); }
void br_bit(int a) { if (a & 16) f(); }
int loop(int *p, int n) { int s = 0; for (int i = 0; i < n; i++) s += p[i]; return s; }
