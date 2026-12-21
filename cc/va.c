/* Variadic functions. */
#include <stdarg.h>
int sum(int n, ...) { va_list ap; va_start(ap, n); int s = 0; while (n--) s += va_arg(ap, int); va_end(ap); return s; }
long long suml(int n, ...) { va_list ap; va_start(ap, n); long long s = 0; while (n--) s += va_arg(ap, long long); va_end(ap); return s; }
double sumd(int n, ...) { va_list ap; va_start(ap, n); double s = 0; while (n--) s += va_arg(ap, double); va_end(ap); return s; }
extern int vf(int, ...);
int call_v(void) { return vf(1, 2, 3LL, 4.0, 5); }
int sizeof_va(void) { return sizeof(va_list); }
