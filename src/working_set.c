/*
This only run when the memory is getting full.
For a specified amount of references, the tracker estimate the working set.
The page outside of working set is evicted for allocating more memory. 

A second solution is to compress the pages. This will be planned later.

Plan is to write the function here and inject them into kernel.c,
so that minimal code is rewritten on that file. Dunno if it work.
*/


