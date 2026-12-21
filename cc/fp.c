/* float and double without an FPU: soft-float calls and where values go. */
float fadd(float a, float b) { return a + b; }
float fmul(float a, float b) { return a * b; }
double dadd(double a, double b) { return a + b; }
double ddiv(double a, double b) { return a / b; }
int f2i(float a) { return a; }
float i2f(int a) { return a; }
double f2d(float a) { return a; }
int fcmp(float a, float b) { return a < b; }
double d_if(int a, float b, double c) { return c; }
float f5(float a, float b, float c, float d, float e) { return e; }
