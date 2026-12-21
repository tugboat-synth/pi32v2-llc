/* Structures by value, as arguments and as results. */
struct s1 { int a; };
struct s2 { int a, b; };
struct s3 { int a, b, c; };
struct s5 { int a, b, c, d, e; };
struct sc { char a, b, c; };
struct sh { short a; char b; };
struct sl { long long a; };
int p1(struct s1 s) { return s.a; }
int p2(struct s2 s) { return s.b; }
int p3(struct s3 s) { return s.c; }
int p5(struct s5 s) { return s.e; }
int pc(struct sc s) { return s.c; }
int i_p2(int x, struct s2 s) { return s.a; }
int iii_p2(int x, int y, int z, struct s2 s) { return s.b; }
struct s1 r1(int a) { struct s1 r = { a }; return r; }
struct s2 r2(int a) { struct s2 r = { a, a + 1 }; return r; }
struct s3 r3(int a) { struct s3 r = { a, a + 1, a + 2 }; return r; }
struct sc rc(int a) { struct sc r = { a, a, a }; return r; }
struct sl rl(long long a) { struct sl r = { a }; return r; }
extern struct s3 ext_r3(struct s3);
int call_r3(void) { struct s3 a = { 1, 2, 3 }; return ext_r3(a).b; }
extern struct s2 ext_r2(struct s2);
int call_r2(void) { struct s2 a = { 1, 2 }; return ext_r2(a).b; }
