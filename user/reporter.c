#include "kernel/types.h"
#include "kernel/stat.h"
#include "user/user.h"
#include "kernel/fcntl.h"
#include <stdarg.h>

int main(){
    while (1){
        genProcessReport();
        pause(1);
    }
}