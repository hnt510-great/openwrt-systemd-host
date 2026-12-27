#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Run in a disposable x86_64 desktop guest with gcc-full and no GPU passthrough.
set -eu
export LC_ALL=C
work=$(mktemp -d /tmp/gcc16.XXXXXX)
trap 'rm -rf "$work"' EXIT
cd "$work"

test "$(gcc -dumpmachine)" = x86_64-openwrt-linux-gnu
test "$(gcc -dumpversion)" = 16
gcc -dumpfullversion
apk --no-network info -e gcc-full gcc-multilib gcc-offload-nvptx gcc-offload-amdgcn

cat > answer.c <<'EOF'
#include <stdio.h>
int main(void) { printf("%d\n", 6 * 7); }
EOF
cat > thread.cc <<'EOF'
#include <cstdio>
#include <thread>
static_assert(__cplusplus >= 202002L && _GLIBCXX_USE_CXX11_ABI == 1);
int main() {
    int n = 0;
    std::thread t([&] { try { throw 42; } catch (int i) { n = i; } });
    t.join();
    std::printf("%d\n", n);
}
EOF
cat > sum.f90 <<'EOF'
program total
  print '(I0)', sum([11, 13, 18])
end program
EOF
cat > message.m <<'EOF'
#include <objc/Object.h>
#include <stdio.h>
@interface Calc : Object
+ (int)answer;
@end
@implementation Calc
+ (int)answer { return 42; }
@end
int main(void) { printf("%d\n", [Calc answer]); return 0; }
EOF
cp message.m message.mm
cat > exchange.go <<'EOF'
package main
import "fmt"
func main() {
    c := make(chan int)
    go func() { c <- 42 }()
    fmt.Println(<-c)
}
EOF
cat > total.d <<'EOF'
import std.algorithm, std.stdio;
void main() { int[] numbers = [11, 13, 18]; writeln(numbers.sum); }
EOF
cat > answer.adb <<'EOF'
with Ada.Text_IO;
procedure Answer is
begin
   Ada.Text_IO.Put_Line ("42");
end Answer;
EOF
cat > Main.mod <<'EOF'
MODULE Main;
FROM InOut IMPORT WriteString, WriteLn;
BEGIN
   IF 6 * 7 = 42 THEN WriteString("42"); WriteLn END
END Main.
EOF
cat > total.a68 <<'EOF'
BEGIN
   IF 6 * 7 = 42 THEN puts ("42'n") FI
END
EOF

check_program() {
	readelf -h "$1" | grep -q "Class:.*ELF$2"
	result=$("./$1")
	test "$result" = 42
	echo "PASS $1 ELF$2"
}

gcc -O2 -flto answer.c -o default
check_program default 64
for bits in 64 32; do
	mode="-m$bits"
	gcc "$mode" -O2 answer.c -o c
	g++ "$mode" -O2 -pthread thread.cc -o cxx
	gfortran "$mode" sum.f90 -o fortran
	gcc "$mode" message.m -lobjc -o objc
	g++ "$mode" message.mm -lobjc -o objcxx
	gccgo "$mode" exchange.go -o go
	gdc "$mode" total.d -o d
	adalib=$(gcc "$mode" -print-file-name=adalib)
	gnatmake -q -f "$mode" --RTS="$(dirname "$adalib")" -o ada answer.adb
	gm2 "$mode" -fpim -fscaffold-main -c Main.mod
	gm2 "$mode" -fpim Main.o -o modula2
	ga68 "$mode" -fstropping=upper -shared-libga68 total.a68 -o algol68
	for exe in c cxx fortran objc objcxx go d ada modula2 algol68; do
		check_program "$exe" "$bits"
	done
done

# The COBOL runtime is x86_64 only.
cat > calc.cob <<'EOF'
IDENTIFICATION DIVISION.
PROGRAM-ID. CALCTEST.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 NUM PIC 99.
PROCEDURE DIVISION.
    COMPUTE NUM = 6 * 7
    DISPLAY NUM
    STOP RUN.
EOF
gcobol -ffree-form -main calc.cob -o cobol
check_program cobol 64

cat > target.c <<'EOF'
#include <omp.h>
#include <stdio.h>
int main(void) {
    int n = 7, initial = 0;
    #pragma omp target map(tofrom:n,initial)
    {
        n *= 6;
        initial = omp_is_initial_device();
    }
    printf("%d\n", n);
    return !initial || omp_get_num_devices() != 0;
}
EOF
gcc -O2 -fopenmp target.c -o offload
nm offload > symbols
grep -q nvptx_data symbols
grep -q gcn_data symbols
check_program offload 64
if OMP_TARGET_OFFLOAD=MANDATORY ./offload > mandatory.log 2>&1; then
	echo "Mandatory offload unexpectedly fell back to the CPU" >&2
	exit 1
fi
grep -Eqi 'offload.*mandatory|mandatory.*offload' mandatory.log
echo 'PASS NVPTX, AMDGCN and CPU fallback'
