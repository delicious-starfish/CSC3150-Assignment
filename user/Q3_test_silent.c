#include "kernel/types.h"
#include "kernel/stat.h"
#include "user/user.h"
#include "kernel/fcntl.h"
#include <stdarg.h>


void busy_wait(int ticks) {
    volatile int i =0;
    while (i<ticks) {
        i++;
    }
}

void cpu_worker(int id, int duration) {
    // int pid = getpid();
    int work_units = duration / 100;
    
    // printf("[START] PID %d (CPU Worker %d) started - will do %d work units", 
    //               pid, id, work_units);
    for (int i = 0; i < work_units; i++) {
        busy_wait(1000*work_units); 
        // if (i % 100 == 0) {
        //     printf("[OBSERVE] PID %d completed %d/%d work units\n", 
        //                  pid, i, work_units);
        // }
    }
    
    // printf("[Finish] PID %d (CPU Worker %d) completed all %d work units\n", 
    //               pid, id, work_units);
    exit(0);
}

void io_worker(int id, int duration) {
    // int pid = getpid();
    int io_operations = duration / 200;
    
    // printf("[TEST] PID %d (IO Worker %d) started - will do %d IO operations\n", 
    //               pid, id, io_operations);
    
    for (int i = 0; i < io_operations; i++) {
        busy_wait(80000);   
        // printf("[OBSERVE] PID %d completed CPU operation %d/%d\n", 
        //              pid, i + 1, io_operations);
        pause(1);        
        // printf("[OBSERVE] PID %d completed IO operation %d/%d\n", 
        //              pid, i + 1, io_operations);
    }
    
    // printf("[TEST] PID %d (IO Worker %d) completed all %d IO operations\n", 
    //               pid, id, io_operations);
    exit(0);
}


void mixed_worker(int id, int duration) {
    // int pid = getpid();
    int cycles = duration / 300;
    
    // printf("[TEST] PID %d (Mixed Worker %d) started - will do %d cycles\n", 
    //               pid, id, cycles);
    
    for (int i = 0; i < cycles; i++) {
        busy_wait(150);
        pause(8);
        busy_wait(50);
    }
    // printf("[TEST] PID %d (Mixed Worker %d) completed all %d cycles\n", 
    //               pid, id, cycles);
    exit(0);
}

int main(int argc, char *argv[]) {

    //解决并发写入造成stdout缓存区竞争
    int p[2];
    if (pipe(p) < 0){
        // printf("Failed to Create Pipe!!!\n");
        exit(-1);
    }
    
    // printf("\n");
    // printf("===============================================\n");
    // printf("=        MLFQ Scheduler Test Program         =\n");
    // printf("=        Testing SECH under MLFQ            =\n");
    // printf("===============================================\n");
    // printf("===============================================\n\n");
    
    // printf("[TEST] Starting basic MLFQ test with mixed workloads\n");
    //对于每一个子进程: 它只写入管道，不读取管道。其写入的stdout要被重定向至管道的写入端
    // 11.3日： 测试后管道无法解决竞争问题
    if (fork() == 0) {
        //子进程用不着读取管道
        close(p[0]);
        //关闭标准输出 stdout
        close(1);
        //复制p[1]到目前最小可用的文件描述符上面，而最小可用的文件描述符就是刚刚关掉的stdout(1)
        dup(p[1]);
        //复制已经完成，目前的p[1]只是一个多余的句柄
        close(p[1]);
        cpu_worker(1, 20000);   
    }
    pause(1);  
    if (fork() == 0){
        close(p[0]);
        close(1);
        dup(p[1]);
        close(p[1]); 
        io_worker(1, 20000);
    }      
    pause(1); 
    if (fork() == 0){ 
        close(p[0]);
        close(1);
        dup(p[1]);
        close(p[1]); 
        cpu_worker(1, 25000); 
    }
    pause(1); 
    if (fork() == 0){
        close(p[0]);
        close(1);
        dup(p[1]);
        close(p[1]); 
        cpu_worker(2, 18000);
    }    
    pause(1); 
    if (fork() == 0){
        close(p[0]);
        close(1);
        dup(p[1]);
        close(p[1]); 
        io_worker(2, 22000);  
    }  
    int children = 0;
    children = 5;

    
    // printf("[TEST] Waiting for %d child processes to complete...\n", children);
    
    //父进程开始打印数据，用不着写入端，遂关闭
    close(p[1]);
    char buf[512];
    int n;
    //该循环直到所有的子进程都关闭自己的管道写入端才会退出（也就是子进程退出，关闭了stdout）
    while((n = read(p[0], buf, sizeof(buf))) > 0) {
        write(1, buf, n); 
    }
    int completed = 0;
    while (completed < children) {

        int status;
        int pid = wait(&status);
        if (pid > 0) {
            // printf("[TEST] Child PID %d exited with status %d\n", pid, status);
            completed++;
        }
    }
    
    // printf("\n");
    // printf("===============================================\n");
    // printf("=           Processes completed: %d          =\n", completed);
    // printf("===============================================\n\n");
    exit(0);
}