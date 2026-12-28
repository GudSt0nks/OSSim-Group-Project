/*
For a specified amount of references, the tracker estimate the working set.
If the memory is full, the kernel will suspend the process with LRU working set.

Plan is to write the function here and inject them into kernel.c,
so that minimal code is rewritten on that file. Dunno if it work.
*/


