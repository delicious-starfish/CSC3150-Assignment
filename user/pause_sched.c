#include "kernel/types.h"
#include "user/user.h"

int
main(int argc, char **argv)
{
  (void)argc;
  (void)argv;
  schedulerpause();
  printf("Scheduler paused.\n");
  exit(0);
}


