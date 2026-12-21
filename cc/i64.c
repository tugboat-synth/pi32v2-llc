/* 64-bit values: pairs, their alignment, mixing with 32-bit ones. */
long long l1(long long a) { return a; }
long long l2(long long a, long long b) { return b; }
long long l_il(int a, long long b) { return b; }
long long l_iil(int a, int b, int c, long long d) { return d; }
long long l_lll(long long a, long long b, long long c) { return c; }
int l_li(long long a, int b) { return b; }
extern long long ext_l(int, long long, int, long long);
long long call_l(void) { return ext_l(1, 2, 3, 4) + 1; }
long long mul(long long a, long long b) { return a * b; }
long long divs(long long a, long long b) { return a / b; }
unsigned long long divu(unsigned long long a, unsigned long long b) { return a / b; }
long long shl(long long a, int n) { return a << n; }
long long ashr(long long a, int n) { return a >> n; }
int d32(int a, int b) { return a / b; }
unsigned u32(unsigned a, unsigned b) { return a % b; }
