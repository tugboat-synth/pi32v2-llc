/* Switch tables, globals, constants, atomics, interrupt-style attributes. */
int gv; static int sv; extern int ev; const char str[] = "hello";
int rd(void) { return gv + sv + ev; }
int sw(int x) { switch (x) { case 0: return 11; case 1: return 22; case 2: return 33; case 3: return 44; case 4: return 55; case 5: return 66; case 6: return 77; default: return 0; } }
int bigc(void) { return 0x12345678; }
int cas(int *p) { return __sync_val_compare_and_swap(p, 1, 2); }
int xadd(int *p) { return __sync_fetch_and_add(p, 3); }
void (*fp)(int); void icall(void) { fp(5); }
void cpy(char *d, const char *s, int n) { __builtin_memcpy(d, s, n); }
void clr(char *d, int n) { __builtin_memset(d, 0, n); }
struct big { int a[10]; }; void scpy(struct big *a, struct big *b) { *a = *b; }
