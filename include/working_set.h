#ifndef OSSIM_WORKING_SET_H
#define OSSIM_WORKING_SET_H

#include "process.h"

void   working_set_record_ref(pcb_t *p, int page);
void   track_working_set(void);
pcb_t *determine_process(void);
void   suspend_process(int pid);
void   restore_process(int pid);
void   working_set_tick(void);
void   working_set_process_exit(void);

#endif
