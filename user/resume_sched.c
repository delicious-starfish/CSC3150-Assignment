#include "kernel/types.h"
#include "user/user.h"

int
main(int argc, char **argv)
{
  (void)argc;
  (void)argv;
  schedulerresume();
  printf("Scheduler resumed.\n");
  exit(0);
}


