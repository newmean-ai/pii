/* newmean_pii._core: the vault's search in C (_search.c). */
#ifndef NEWMEAN_PII_SEARCH_H
#define NEWMEAN_PII_SEARCH_H

#include <Python.h>

/* readings(text, reach) -> list (escaped_readings in _vault.py, without the text and the arrays) */
PyObject *search_readings(PyObject *mod, PyObject *args);

/* space_reading(text) -> None | (reading, map: a Map of its places) (_space_reading in _vault.py) */
PyObject *search_space_reading(PyObject *mod, PyObject *args);

/* first_past(ranges, a) -> the first i with ranges[i][1] > a (the scan of _with_known_ranges in _redactor.py) */
PyObject *search_first_past(PyObject *mod, PyObject *args);

/* adds the Trie type to the module; 0, or -1 with an exception set */
int search_exec(PyObject *mod);

#endif
