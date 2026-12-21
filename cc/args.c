/* Integer arguments and results: which registers, when the stack. */
int a1(int a) { return a; }
int a4(int a, int b, int c, int d) { return d; }
int a5(int a, int b, int c, int d, int e) { return e; }
int a8(int a, int b, int c, int d, int e, int f, int g, int h) { return h + f; }
extern int ext8(int, int, int, int, int, int, int, int);
int c8(void) { return ext8(1, 2, 3, 4, 5, 6, 7, 8) + 1; }
signed char sc(signed char a) { return a; }
unsigned char uc(unsigned char a) { return a; }
short ss(short a) { return a; }
unsigned short us(unsigned short a) { return a; }
extern int take_c(signed char, unsigned char, short, unsigned short);
int pass_c(int x) { return take_c(x, x, x, x) + 1; }
char plain_char(char c) { return c; }
void *ptr(void *p, int i) { return (char *)p + i; }
