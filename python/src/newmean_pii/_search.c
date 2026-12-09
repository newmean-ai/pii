/* newmean_pii._core: the vault's search in C (1.7.3 T4, item 38): the readings of a text through its escapes
 * (escaped_readings in _vault.py) and the search index (_Trie in _vault.py). Each is the same algorithm as the Python
 * code, step for step, so that its output is the same object for object; _vault.py uses these when _core is there and
 * its own code when it is not, and the tests run both.
 *
 * Text goes in as UCS-4 (PyUnicode_AsUCS4Copy) and comes out as UTF-32 decoded with "surrogatepass", so a place is a
 * Python str index and a lone surrogate is kept. Places are int32 (Python's array("i")): a text of 2**31 - 1 or more
 * code points is refused with OverflowError. Every buffer grows through grow(), which checks for overflow; every
 * function frees what it allocated on every path. The GIL is held throughout (Python objects are made as the work
 * goes); in a free-threaded build the trie is guarded by a critical section on the object. Limited API (abi3, 3.9)
 * except where Py_GIL_DISABLED says otherwise. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include <stdint.h>
#include <string.h>
#include <wchar.h>

#include "_search.h"

typedef Py_UCS4 cp_t;

#define MAX_PLACE ((Py_ssize_t)INT32_MAX - 1)
#define MAX_DEPTH 4       /* _MAX_DEPTH */
#define ESCAPE_REACH 16   /* _ESCAPE_REACH */
#define PART_LENGTH 4096  /* _PART_LENGTH */
#define BS ((cp_t)92)

/* ---- growable buffers ---------------------------------------------------------------------------------------- */

/* Makes room for need more items of size bytes each in *p (holding *n of *cap): 0, or -1 with MemoryError set. */
static int grow(void **p, Py_ssize_t *cap, Py_ssize_t n, Py_ssize_t need, size_t size) {
  if (need < 0 || n > PY_SSIZE_T_MAX - need) {
    PyErr_NoMemory();
    return -1;
  }
  Py_ssize_t want = n + need;
  if (want <= *cap) return 0;
  Py_ssize_t c = *cap < 16 ? 16 : *cap;
  while (c < want) {
    if (c > PY_SSIZE_T_MAX / 2) {
      c = want;
      break;
    }
    c *= 2;
  }
  if ((size_t)c > (size_t)PY_SSIZE_T_MAX / size) {
    PyErr_NoMemory();
    return -1;
  }
  void *q = PyMem_Realloc(*p, (size_t)c * size);
  if (!q) {
    PyErr_NoMemory();
    return -1;
  }
  *p = q;
  *cap = c;
  return 0;
}

/* A reading being made: its code points and its map (map[i]: where character i starts in the text read; map[len] is
 * the length of that text). */
typedef struct {
  cp_t *s;
  Py_ssize_t n, cap;
  int32_t *m;
  Py_ssize_t mn, mcap;
  int borrowed; /* s and m are reused buffers (scratch_get): never grown or freed here */
} Out;

static void out_free(Out *o) {
  if (!o->borrowed) {
    PyMem_Free(o->s);
    PyMem_Free(o->m);
  }
  memset(o, 0, sizeof *o);
}

/* room for k more characters and k more places: 0, or -1 with an exception set */
static int out_room(Out *o, Py_ssize_t k) {
  if (o->borrowed) {
    if (k < 0 || o->n > o->cap - k || o->mn > o->mcap - k) {
      PyErr_SetString(PyExc_SystemError, "_core: a reading longer than the room made for it");
      return -1;
    }
    return 0;
  }
  if (grow((void **)&o->s, &o->cap, o->n, k, sizeof(cp_t)) < 0 || grow((void **)&o->m, &o->mcap, o->mn, k, sizeof(int32_t)) < 0)
    return -1;
  return 0;
}

/* ---- reused buffers ------------------------------------------------------------------------------------------------
 * The buffers of one call (a copy of the text as UCS-4, the reading being made) are taken from a few that are kept
 * between calls instead of being made and freed for every text and every step: making and freeing them over and over
 * among the long-lived objects of a call raised its peak resident memory (B5 (e) of the 1.7.3 standard). One call at a
 * time takes them, with the GIL held; a call that finds them taken (another thread, or a call made again from code that
 * ran inside this one) and a free-threaded build make their own. A slot keeps at most SCRATCH_KEEP bytes between calls. */
#define SCRATCH_SLOTS 4
#define SCRATCH_KEEP ((size_t)1 << 20)
static void *scratch_p[SCRATCH_SLOTS];
static size_t scratch_cap[SCRATCH_SLOTS];
static int scratch_busy;

/* 1 when this call has the reused buffers, 0 when it makes its own */
static int scratch_take(void) {
#ifdef Py_GIL_DISABLED
  return 0;
#else
  if (scratch_busy) return 0;
  scratch_busy = 1;
  return 1;
#endif
}

static void scratch_give(int taken) {
  if (!taken) return;
  for (int k = 0; k < SCRATCH_SLOTS; k++) {
    if (scratch_cap[k] > SCRATCH_KEEP) {
      PyMem_Free(scratch_p[k]);
      scratch_p[k] = NULL;
      scratch_cap[k] = 0;
    }
  }
  scratch_busy = 0;
}

/* `bytes` bytes: slot k of the reused buffers when the call has them (*own = 0), else a new buffer (*own = 1, the
 * caller frees it). NULL with MemoryError set on failure. */
static void *scratch_get(int taken, int k, size_t bytes, int *own) {
  if (bytes == 0) bytes = 1;
  if (!taken) {
    *own = 1;
    void *p = PyMem_Malloc(bytes);
    if (!p) PyErr_NoMemory();
    return p;
  }
  *own = 0;
  if (scratch_cap[k] < bytes) {
    /* (a slot is made at SCRATCH_KEEP bytes at once, or at what is asked when that is more: it is not made again for
     * every text a little longer than the last) */
    size_t want = bytes < SCRATCH_KEEP ? SCRATCH_KEEP : bytes;
    PyMem_Free(scratch_p[k]);
    scratch_p[k] = PyMem_Malloc(want);
    scratch_cap[k] = scratch_p[k] ? want : 0;
    if (!scratch_p[k]) {
      PyErr_NoMemory();
      return NULL;
    }
  }
  return scratch_p[k];
}

/* frees p when it is a buffer of its own (not a reused one) */
static void drop(void *p, int own) {
  if (own) PyMem_Free(p);
}

/* text as UCS-4 in slot k (or a new buffer): NULL with an exception set on failure */
static cp_t *ucs4_in(int taken, int k, PyObject *text, Py_ssize_t n, int *own) {
  if (n < 0 || (size_t)n > (size_t)PY_SSIZE_T_MAX / sizeof(cp_t) - 1) {
    PyErr_NoMemory();
    return NULL;
  }
  cp_t *b = scratch_get(taken, k, (size_t)(n + 1) * sizeof(cp_t), own);
  if (!b) return NULL;
  if (n > 0 && PyUnicode_AsUCS4(text, b, n, 0) == NULL) {
    if (*own) PyMem_Free(b);
    return NULL;
  }
  return b;
}

/* text[a:b] as it is written, each character mapped to its place */
static int out_copy(Out *o, const cp_t *t, Py_ssize_t a, Py_ssize_t b) {
  if (b <= a) return 0;
  Py_ssize_t k = b - a;
  if (out_room(o, k) < 0) return -1;
  memcpy(o->s + o->n, t + a, (size_t)k * sizeof(cp_t));
  for (Py_ssize_t i = 0; i < k; i++) o->m[o->mn + i] = (int32_t)(a + i);
  o->n += k;
  o->mn += k;
  return 0;
}

/* Room for a reading of a text of n characters at once (a reading is never longer than its text; the map has one more
 * place): no buffer grows past what it needs by doubling. 0, or -1 with MemoryError set. */
static int out_reserve(Out *o, Py_ssize_t n, int taken) {
  if (n < 0 || n >= MAX_PLACE || o->s || o->m) {
    PyErr_SetString(PyExc_SystemError, "_core: a reading reserved twice or too long");
    return -1;
  }
  int own_s = 1, own_m = 1;
  o->s = scratch_get(taken, 2, (size_t)(n > 0 ? n : 1) * sizeof(cp_t), &own_s);
  o->m = o->s ? scratch_get(taken, 3, (size_t)(n + 1) * sizeof(int32_t), &own_m) : NULL;
  o->borrowed = !own_s;
  if (!o->s || !o->m) {
    out_free(o);
    return -1;
  }
  o->cap = n > 0 ? n : 1;
  o->mcap = n + 1;
  return 0;
}

/* one character c read at place at */
static int out_put(Out *o, cp_t c, Py_ssize_t at) {
  if (out_room(o, 1) < 0) return -1;
  o->s[o->n++] = c;
  o->m[o->mn++] = (int32_t)at;
  return 0;
}

/* the end: text[pos:] as it is written and map[len] = n */
static int out_finish(Out *o, const cp_t *t, Py_ssize_t pos, Py_ssize_t n) {
  if (out_copy(o, t, pos, n) < 0) return -1;
  if (o->borrowed ? o->mn >= o->mcap : grow((void **)&o->m, &o->mcap, o->mn, 1, sizeof(int32_t)) < 0) {
    if (!PyErr_Occurred()) PyErr_SetString(PyExc_SystemError, "_core: a map longer than the room made for it");
    return -1;
  }
  o->m[o->mn++] = (int32_t)n;
  return 0;
}

/* ---- characters ---------------------------------------------------------------------------------------------- */

static int hexval(cp_t c) {
  if (c >= '0' && c <= '9') return (int)(c - '0');
  if (c >= 'a' && c <= 'f') return (int)(c - 'a' + 10);
  if (c >= 'A' && c <= 'F') return (int)(c - 'A' + 10);
  return -1;
}

/* the value of k hex digits at t[i:i+k] ([0-9a-fA-F]{k}), or -1 */
static int64_t hexrun(const cp_t *t, Py_ssize_t n, Py_ssize_t i, int k) {
  if (i < 0 || i > n - k) return -1;
  int64_t v = 0; /* (eight digits fill 32 bits: not a long, which has 32 on Windows) */
  for (int j = 0; j < k; j++) {
    int h = hexval(t[i + j]);
    if (h < 0) return -1;
    v = v * 16 + h;
  }
  return v;
}

/* _SPACE */
static int is_space(cp_t c) {
  return (c >= 9 && c <= 13) || c == 32 || c == 0x85 || c == 0xA0 || c == 0x1680 || (c >= 0x2000 && c <= 0x200A) || c == 0x2028 ||
         c == 0x2029 || c == 0x202F || c == 0x205F || c == 0x3000;
}

/* _NARROW: full-width ASCII as ASCII and U+3000 as a space, one for one */
static int narrow(cp_t *s, Py_ssize_t n) {
  int any = 0;
  for (Py_ssize_t i = 0; i < n; i++) {
    cp_t c = s[i];
    if (c >= 0xFF01 && c <= 0xFF5E) {
      s[i] = c - 0xFEE0;
      any = 1;
    } else if (c == 0x3000) {
      s[i] = 0x20;
      any = 1;
    }
  }
  return any;
}

static int has(const cp_t *t, Py_ssize_t n, cp_t c) {
  for (Py_ssize_t i = 0; i < n; i++)
    if (t[i] == c) return 1;
  return 0;
}

/* whether BS followed by a is in t (or by b, when b is not 0) */
static int has_after_bs(const cp_t *t, Py_ssize_t n, cp_t a, cp_t b) {
  for (Py_ssize_t i = 0; i + 1 < n; i++)
    if (t[i] == BS && (t[i + 1] == a || (b && t[i + 1] == b))) return 1;
  return 0;
}

/* The code point of a UTF-8 character of k bytes (2 to 4; continuation bytes already checked as 10xxxxxx), as Python's
 * strict decoder reads it, or -1 where it refuses it (a longer way to write a shorter one, a surrogate, past U+10FFFF). */
static int64_t utf8_char(const int *b, int k) {
  if (k == 2) {
    if (b[0] < 0xC2 || b[0] > 0xDF) return -1;
    return ((int64_t)(b[0] & 0x1F) << 6) | (b[1] & 0x3F);
  }
  if (k == 3) {
    if (b[0] < 0xE0 || b[0] > 0xEF) return -1;
    if (b[0] == 0xE0 && b[1] < 0xA0) return -1;
    if (b[0] == 0xED && b[1] > 0x9F) return -1;
    return ((int64_t)(b[0] & 0x0F) << 12) | ((int64_t)(b[1] & 0x3F) << 6) | (b[2] & 0x3F);
  }
  if (k == 4) {
    if (b[0] < 0xF0 || b[0] > 0xF4) return -1;
    if (b[0] == 0xF0 && b[1] < 0x90) return -1;
    if (b[0] == 0xF4 && b[1] > 0x8F) return -1;
    return ((int64_t)(b[0] & 0x07) << 18) | ((int64_t)(b[1] & 0x3F) << 12) | ((int64_t)(b[2] & 0x3F) << 6) | (b[3] & 0x3F);
  }
  return -1;
}

/* how many more bytes a UTF-8 character with this first byte takes; -1 for none */
static int utf8_more(int first) {
  return first < 0x80 ? 0 : (first >= 0xC2 && first <= 0xDF) ? 1 : (first >= 0xE0 && first <= 0xEF) ? 2 : (first >= 0xF0 && first <= 0xF4) ? 3 : -1;
}

/* ---- the steps ------------------------------------------------------------------------------------------------- */

#define LOW_ANY 0
#define LOW_POWER 1
#define LOW_ONE 2

/* _escape_at: the escape the character at end starts after a backslash: 1 with *code and *stop, or 0 */
static int escape_at(const cp_t *t, Py_ssize_t n, Py_ssize_t end, int shrt, int low, cp_t *code, Py_ssize_t *stop) {
  if (end < n && t[end] == 'u') {
    int64_t v = hexrun(t, n, end + 1, 4);
    if (v < 0) return 0;
    Py_ssize_t s = end + 5;
    if (v >= 0xD800 && v <= 0xDBFF) {
      /* _UNICODE_ESCAPE.match(text, stop): backslashes, "u", four hex digits */
      Py_ssize_t k = s;
      while (k < n && t[k] == BS) k++;
      Py_ssize_t run = k - s;
      if (run >= 1 && k < n && t[k] == 'u') {
        int64_t lo = hexrun(t, n, k + 1, 4);
        if (lo >= 0xDC00 && lo <= 0xDFFF && (low == LOW_ANY || run == 1 || (low == LOW_POWER && (run & (run - 1)) == 0))) {
          v = 0x10000 + ((v - 0xD800) << 10) + (lo - 0xDC00);
          s = k + 5;
        }
      }
    }
    *code = (cp_t)v;
    *stop = s;
    return 1;
  }
  if (shrt && end < n) {
    cp_t c = t[end], r = 0;
    switch (c) {
      case 'n': r = '\n'; break;
      case 'r': r = '\r'; break;
      case 't': r = '\t'; break;
      case 'b': r = '\b'; break;
      case 'f': r = '\f'; break;
      case '"': r = '"'; break;
      case '/': r = '/'; break;
      case '\'': r = '\''; break;
      default: return 0;
    }
    *code = r;
    *stop = end + 1;
    return 1;
  }
  return 0;
}

/* _py_escape_at: 1 with *code and *stop, or 0 */
static int byte_at(const cp_t *t, Py_ssize_t n, Py_ssize_t i) {
  if (i >= 1 && i < n && t[i] == 'x' && t[i - 1] == BS) {
    int64_t v = hexrun(t, n, i + 1, 2);
    if (v >= 0) return (int)v;
  }
  return -1;
}

static int py_escape_at(const cp_t *t, Py_ssize_t n, Py_ssize_t end, cp_t *code, Py_ssize_t *stop) {
  if (end < n && t[end] == 'U') {
    int64_t v = hexrun(t, n, end + 1, 8);
    if (v >= 0 && v <= 0x10FFFF && !(v >= 0xD800 && v <= 0xDFFF)) {
      *code = (cp_t)v;
      *stop = end + 9;
      return 1;
    }
    return 0;
  }
  int first = byte_at(t, n, end);
  if (first < 0) return 0;
  int more = utf8_more(first);
  int data[4] = {first, 0, 0, 0};
  int k = 1;
  Py_ssize_t s = end + 3;
  for (int x = 0; x < (more > 0 ? more : 0); x++) {
    int nxt = (s < n && t[s] == BS) ? byte_at(t, n, s + 1) : -1;
    if (nxt < 0 || (nxt & 0xC0) != 0x80) break;
    data[k++] = nxt;
    s += 4;
  }
  if (more > 0 && k == more + 1) {
    int64_t c = utf8_char(data, k);
    if (c >= 0) {
      *code = (cp_t)c;
      *stop = s;
      return 1;
    }
  }
  *code = (cp_t)first;
  *stop = end + 3;
  return 1;
}

/* _read_escapes(t, short=True, whole=True): 1 with a reading in o, 0 when nothing was replaced, -1 on error */
static int read_escapes(const cp_t *t, Py_ssize_t n, Out *o) {
  Py_ssize_t pos = 0, i = 0;
  while (i < n) {
    if (t[i] != BS) {
      i++;
      continue;
    }
    Py_ssize_t start = i;
    while (i < n && t[i] == BS) i++;
    Py_ssize_t end = i;
    if (start < pos) continue;
    cp_t code;
    Py_ssize_t stop;
    if (!escape_at(t, n, end, 1, LOW_ANY, &code, &stop)) continue;
    Py_ssize_t stay = start;
    if (out_copy(o, t, pos, stay) < 0 || out_put(o, code, stay) < 0) return -1;
    pos = stop;
  }
  if (pos == 0) return 0;
  return out_finish(o, t, pos, n) < 0 ? -1 : 1;
}

/* _unescape_once(t, py) */
static int unescape_once(const cp_t *t, Py_ssize_t n, int py, Out *o) {
  Py_ssize_t pos = 0, i = 0;
  while (i < n) {
    if (t[i] != BS) {
      i++;
      continue;
    }
    Py_ssize_t start = i;
    while (i < n && t[i] == BS) i++;
    Py_ssize_t end = i;
    if (start < pos) continue;
    Py_ssize_t pairs = (end - start) >> 1;
    cp_t code = 0;
    Py_ssize_t stop = 0;
    int d = 0;
    if ((end - start) & 1) {
      if (py) d = py_escape_at(t, n, end, &code, &stop);
      if (!d) d = escape_at(t, n, end, 1, LOW_ONE, &code, &stop);
    }
    if (pairs == 0 && !d) continue;
    if (out_copy(o, t, pos, start) < 0) return -1;
    for (Py_ssize_t k = 0; k < pairs; k++)
      if (out_put(o, BS, start + 2 * k) < 0) return -1;
    if (d) {
      if (out_put(o, code, end - 1) < 0) return -1;
      pos = stop;
    } else {
      pos = start + 2 * pairs;
    }
  }
  if (pos == 0) return 0;
  return out_finish(o, t, pos, n) < 0 ? -1 : 1;
}

/* _percent_reading(t, plus) */
static int percent_reading(const cp_t *t, Py_ssize_t n, int plus, Out *o) {
  Py_ssize_t pos = 0, i = 0;
  while (i < n) {
    if (t[i] == '%' && hexrun(t, n, i + 1, 2) >= 0) {
      Py_ssize_t start = i;
      while (i < n && t[i] == '%' && hexrun(t, n, i + 1, 2) >= 0) i += 3;
      Py_ssize_t count = (i - start) / 3;
      Py_ssize_t k = 0;
      while (k < count) {
        int first = (int)hexrun(t, n, start + 3 * k + 1, 2);
        int more = utf8_more(first);
        int64_t c = -1;
        if (more >= 0 && k + more < count) {
          if (more == 0) {
            c = first;
          } else {
            int data[4] = {first, 0, 0, 0};
            int ok = 1;
            for (int x = 1; x <= more; x++) {
              data[x] = (int)hexrun(t, n, start + 3 * (k + x) + 1, 2);
              if ((data[x] & 0xC0) != 0x80) ok = 0;
            }
            if (ok) c = utf8_char(data, more + 1);
          }
        }
        if (c < 0) {
          k += 1;
          continue;
        }
        Py_ssize_t a = start + 3 * k;
        if (out_copy(o, t, pos, a) < 0 || out_put(o, (cp_t)c, a) < 0) return -1;
        pos = start + 3 * (k + more + 1);
        k += more + 1;
      }
      continue;
    }
    if (t[i] == '+') {
      if (plus) {
        if (out_copy(o, t, pos, i) < 0 || out_put(o, ' ', i) < 0) return -1;
        pos = i + 1;
      }
      i++;
      continue;
    }
    i++;
  }
  if (pos == 0) return 0;
  return out_finish(o, t, pos, n) < 0 ? -1 : 1;
}

/* ---- the readings of one text (_readings_of) ------------------------------------------------------------------ */

static PyObject *unicode_of(const cp_t *s, Py_ssize_t n);
static PyObject *map_of(const int32_t *places, Py_ssize_t n);
static int map_take(PyObject *map, int32_t *at, Py_ssize_t n);

/* One reading. Its code points are held once, as a str (a reading that is the origin of a step is read out of it again
 * for that step only), and its map once, as the bytes of int32 places in the text that are handed over as they are
 * (as a Map, two bytes a place where they fit): no second copy of every reading alive at once (B5 (e) of the 1.7.3
 * standard).
 * The text itself, r[0], is borrowed. */
typedef struct {
  const cp_t *s; /* the text itself (borrowed) for r[0]; NULL for a reading */
  Py_ssize_t n;
  PyObject *map; /* a Map of the n + 1 places in the text (owned); NULL for the text itself */
  uint64_t hash;
  PyObject *str; /* the reading (owned); NULL for the text itself */
} Rd;

typedef struct {
  Rd *r;
  Py_ssize_t n, cap;
  Py_ssize_t *slots; /* open addressing over r, -1 empty */
  Py_ssize_t nslots;
} Rds;

static uint64_t hash_of(const cp_t *s, Py_ssize_t n) {
  uint64_t h = 1469598103934665603ULL;
  for (Py_ssize_t i = 0; i < n; i++) {
    h ^= (uint64_t)s[i];
    h *= 1099511628211ULL;
  }
  return h ^ (uint64_t)n;
}

static void rds_free(Rds *d) {
  for (Py_ssize_t i = 1; i < d->n; i++) {
    Py_XDECREF(d->r[i].map);
    Py_XDECREF(d->r[i].str);
  }
  PyMem_Free(d->r);
  PyMem_Free(d->slots);
  memset(d, 0, sizeof *d);
}

static int rds_rehash(Rds *d, Py_ssize_t want) {
  Py_ssize_t ns = 64;
  while (ns < want * 2) {
    if (ns > PY_SSIZE_T_MAX / 4) {
      PyErr_NoMemory();
      return -1;
    }
    ns *= 2;
  }
  if ((size_t)ns > (size_t)PY_SSIZE_T_MAX / sizeof(Py_ssize_t)) {
    PyErr_NoMemory();
    return -1;
  }
  Py_ssize_t *sl = PyMem_Malloc((size_t)ns * sizeof(Py_ssize_t));
  if (!sl) {
    PyErr_NoMemory();
    return -1;
  }
  for (Py_ssize_t i = 0; i < ns; i++) sl[i] = -1;
  for (Py_ssize_t i = 0; i < d->n; i++) {
    Py_ssize_t k = (Py_ssize_t)(d->r[i].hash & (uint64_t)(ns - 1));
    while (sl[k] >= 0) k = (k + 1) & (ns - 1);
    sl[k] = i;
  }
  PyMem_Free(d->slots);
  d->slots = sl;
  d->nslots = ns;
  return 0;
}

/* Whether s is held already (the seen set): 1, 0, or -1 with an exception set. A reading held as a str is compared as a
 * str, s made a str for that (into *str, which the caller owns) the first time one has the same hash and length. */
static int rds_seen(const Rds *d, const cp_t *s, Py_ssize_t n, uint64_t h, PyObject **str) {
  Py_ssize_t k = (Py_ssize_t)(h & (uint64_t)(d->nslots - 1));
  while (d->slots[k] >= 0) {
    const Rd *r = &d->r[d->slots[k]];
    if (r->hash == h && r->n == n) {
      if (r->str == NULL) {
        if (memcmp(r->s, s, (size_t)n * sizeof(cp_t)) == 0) return 1;
      } else {
        if (*str == NULL && (*str = unicode_of(s, n)) == NULL) return -1;
        int eq = PyObject_RichCompareBool(*str, r->str, Py_EQ);
        if (eq != 0) return eq;
      }
    }
    k = (k + 1) & (d->nslots - 1);
  }
  return 0;
}

/* takes map and str (owned from here on, released on failure too) */
static int rds_add(Rds *d, Py_ssize_t n, PyObject *map, uint64_t h, PyObject *str) {
  if (grow((void **)&d->r, &d->cap, d->n, 1, sizeof(Rd)) < 0 || ((d->n + 1) * 2 > d->nslots && rds_rehash(d, d->n + 1) < 0)) {
    Py_DECREF(map);
    Py_DECREF(str);
    return -1;
  }
  d->r[d->n] = (Rd){NULL, n, map, h, str};
  Py_ssize_t k = (Py_ssize_t)(h & (uint64_t)(d->nslots - 1));
  while (d->slots[k] >= 0) k = (k + 1) & (d->nslots - 1);
  d->slots[k] = d->n;
  d->n++;
  return 0;
}

/* Every reading of t (n code points) within four steps, nearest first, each once: into d after d->r[0], which is the
 * text itself (borrowed). 0, or -1 with an exception set. */
static int readings_of(const cp_t *t, Py_ssize_t n, Py_ssize_t start, Rds *d, int taken) {
  if (rds_rehash(d, 16) < 0) return -1;
  if (grow((void **)&d->r, &d->cap, 0, 1, sizeof(Rd)) < 0) return -1;
  d->r[0] = (Rd){t, n, NULL, hash_of(t, n), NULL};
  d->n = 1;
  d->slots[(Py_ssize_t)(d->r[0].hash & (uint64_t)(d->nslots - 1))] = 0;
  Py_ssize_t level_a = 0, level_b = 1; /* the level: readings [a, b) */
  for (int depth = 0; depth < MAX_DEPTH; depth++) {
    Py_ssize_t next_a = d->n;
    for (Py_ssize_t o = level_a; o < level_b; o++) {
      /* the origin's code points: the text itself, or a reading read out of its str for its steps only */
      cp_t *own = NULL;
      int own_fresh = 0;
      const cp_t *os = d->r[0].s;
      Py_ssize_t on = d->r[o].n;
      if (o > 0) {
        own = ucs4_in(taken, 1, d->r[o].str, on, &own_fresh);
        if (!own) return -1;
        os = own;
      }
      for (int step = 0; step < 5; step++) {
        int applies = 0;
        if (step == 0 || step == 1)
          applies = has(os, on, BS);
        else if (step == 2)
          applies = has(os, on, '%');
        else if (step == 3)
          applies = has(os, on, '%') || has(os, on, '+');
        else
          applies = has_after_bs(os, on, 'x', 'U');
        if (!applies) continue;
        Out r = {0};
        if (out_reserve(&r, on, taken) < 0) {
          drop(own, own_fresh);
          return -1;
        }
        int got = step == 0 ? read_escapes(os, on, &r)
                  : step == 1 ? unescape_once(os, on, 0, &r)
                  : step == 2 ? percent_reading(os, on, 0, &r)
                  : step == 3 ? percent_reading(os, on, 1, &r)
                              : unescape_once(os, on, 1, &r);
        if (got <= 0) {
          out_free(&r);
          if (got < 0) {
            drop(own, own_fresh);
            return -1;
          }
          continue;
        }
        narrow(r.s, r.n);
        uint64_t h = hash_of(r.s, r.n);
        PyObject *str = NULL;
        int seen = rds_seen(d, r.s, r.n, h, &str);
        if (seen != 0) {
          out_free(&r);
          Py_XDECREF(str);
          if (seen < 0) {
            drop(own, own_fresh);
            return -1;
          }
          continue;
        }
        if (!str && (str = unicode_of(r.s, r.n)) == NULL) {
          out_free(&r);
          drop(own, own_fresh);
          return -1;
        }
        /* the places in the text (the whole text, not the part), in the buffer of the reading's own map: a reading of
         * the part itself is shifted by start; one of a reading takes the places of that reading's map, which are in
         * the text already. Then the map once, as a Map */
        for (Py_ssize_t i = 0; i < r.mn; i++) {
          int32_t x = r.m[i];
          if (x < 0 || x > on) {
            out_free(&r);
            Py_DECREF(str);
            drop(own, own_fresh);
            PyErr_SetString(PyExc_SystemError, "_core.readings: a place outside its reading");
            return -1;
          }
        }
        int took = d->r[o].map ? map_take(d->r[o].map, r.m, r.mn) : 0;
        if (!d->r[o].map)
          for (Py_ssize_t i = 0; i < r.mn; i++) r.m[i] = (int32_t)(r.m[i] + start);
        PyObject *map = took < 0 ? NULL : map_of(r.m, r.mn);
        if (!map) {
          out_free(&r);
          Py_DECREF(str);
          drop(own, own_fresh);
          return -1;
        }
        /* (the code points live on in str and the places in map: the buffers go now) */
        Py_ssize_t rn = r.n;
        out_free(&r);
        if (rds_add(d, rn, map, h, str) < 0) {
          drop(own, own_fresh);
          return -1;
        }
      }
      drop(own, own_fresh);
    }
    if (d->n == next_a) break;
    level_a = next_a;
    level_b = d->n;
  }
  return 0;
}

/* ---- escaped_readings -------------------------------------------------------------------------------------------- */

static int is_sign(cp_t c) { return c == BS || c == '%' || c == '+'; }

/* _step_over */
static Py_ssize_t step_over(const cp_t *t, Py_ssize_t n, Py_ssize_t at, Py_ssize_t steps, int back) {
  Py_ssize_t i = at;
  for (Py_ssize_t k = 0; k < steps; k++) {
    if (back ? i <= 0 : i >= n) break;
    if (is_space(t[back ? i - 1 : i])) {
      if (back) {
        while (i > 0 && is_space(t[i - 1])) i--;
      } else {
        while (i < n && is_space(t[i])) i++;
      }
    } else {
      i += back ? -1 : 1;
    }
  }
  return i;
}

static int number_char(cp_t c) { return (c >= '0' && c <= '9') || c == '.' || c == 'e' || c == 'E' || c == '+' || c == '-'; }

static int in_number(const cp_t *t, Py_ssize_t i) {
  cp_t c = t[i];
  if ((c >= '0' && c <= '9') || c == '.') return 1;
  if (c == 'e' || c == 'E') return i > 0 && t[i - 1] >= '0' && t[i - 1] <= '9';
  return (c == '+' || c == '-') && i > 0 && (t[i - 1] == 'e' || t[i - 1] == 'E');
}

static Py_ssize_t number_start(const cp_t *t, Py_ssize_t n, Py_ssize_t at, Py_ssize_t floor) {
  if (at <= floor || at >= n || !number_char(t[at - 1]) || !number_char(t[at])) return at;
  Py_ssize_t i = at;
  while (i > floor && in_number(t, i - 1)) i--;
  return i;
}

static Py_ssize_t number_end(const cp_t *t, Py_ssize_t n, Py_ssize_t at, Py_ssize_t ceil) {
  if (ceil > n) ceil = n; /* (it never is: ceil is a place of the text; a guard for the reads below) */
  if (at <= 0 || at >= ceil || !number_char(t[at - 1]) || !number_char(t[at])) return at;
  Py_ssize_t i = at;
  while (i < ceil && in_number(t, i)) i++;
  return i;
}

static PyObject *unicode_of(const cp_t *s, Py_ssize_t n) {
  if (n > PY_SSIZE_T_MAX / 4) return PyErr_NoMemory();
#if WCHAR_MAX > 0xFFFF
  /* (a wchar_t of 32 bits holds a code point as it is, lone surrogates too: the str is made at its size in one step,
   * with no buffer in between; a code point past U+10FFFF cannot come out of a reading) */
  if (sizeof(wchar_t) == sizeof(cp_t) && n > 0) return PyUnicode_FromWideChar((const wchar_t *)(const void *)s, n);
#endif
  int order = 1;
  {
    const uint16_t probe = 1;
    if (*(const uint8_t *)&probe == 1) order = -1; /* little-endian host */
  }
  return PyUnicode_DecodeUTF32((const char *)s, n * 4, "surrogatepass", &order);
}

/* ---- maps ----------------------------------------------------------------------------------------------------------
 * The map of a reading as Python reads it (by index, len, bisect and iteration, as an array("i")): its places, held as
 * two bytes each, the distance from the smallest place, when they all fit in that (the readings of a part of a text:
 * a part is a few thousand characters), else as four (B5 (e) of the 1.7.3 standard: the maps of every reading of a
 * call are alive at once). An index gives the same int as the array would. */
#define MAP_BLOCK_BITS 10 /* places a block of a Map holds: 1,024 */

typedef struct {
  PyObject_HEAD
  PyObject *data; /* bytes: nb int32 bases, then n uint16 distances (each from its block's base); or n int32 places */
  Py_ssize_t n, nb;
  int wide;
} MapObject;

static PyObject *Map_type; /* (made by search_exec) */

static Py_ssize_t Map_len(PyObject *o) { return ((MapObject *)o)->n; }

static PyObject *Map_item(PyObject *o, Py_ssize_t i) {
  MapObject *m = (MapObject *)o;
  if (i < 0 || i >= m->n) {
    PyErr_SetString(PyExc_IndexError, "map index out of range");
    return NULL;
  }
  const char *b = PyBytes_AsString(m->data);
  if (!b) return NULL;
  int32_t v;
  if (m->wide) {
    memcpy(&v, b + (size_t)i * sizeof(int32_t), sizeof v);
    return PyLong_FromLong((long)v);
  }
  uint16_t d;
  memcpy(&v, b + (size_t)(i >> MAP_BLOCK_BITS) * sizeof(int32_t), sizeof v);
  memcpy(&d, b + (size_t)m->nb * sizeof(int32_t) + (size_t)i * sizeof(uint16_t), sizeof d);
  return PyLong_FromLong((long)v + (long)d);
}

static void Map_dealloc(PyObject *o) {
  Py_XDECREF(((MapObject *)o)->data);
  PyTypeObject *type = Py_TYPE(o);
  freefunc f = (freefunc)PyType_GetSlot(type, Py_tp_free);
  f(o);
  Py_DECREF(type);
}

static PyType_Slot Map_slots[] = {
    {Py_sq_length, Map_len},
    {Py_sq_item, Map_item},
    {Py_tp_dealloc, Map_dealloc},
    {Py_tp_doc, "The places of a reading (read-only, by index, len, bisect and iteration, as an array('i'))."},
    {0, NULL},
};

static PyType_Spec Map_spec = {"newmean_pii._core.Map", sizeof(MapObject), 0, Py_TPFLAGS_DEFAULT, Map_slots};

/* places (n int32) as a Map: in blocks of 1,024, each a four-byte base (its smallest place) and two bytes a place (the
 * distance from that base) when every block's places are within 65,535 of each other, else four bytes a place. NULL
 * with an exception set on failure. */
static PyObject *map_of(const int32_t *places, Py_ssize_t n) {
  if (!Map_type) {
    PyErr_SetString(PyExc_SystemError, "_core: the Map type is not made");
    return NULL;
  }
  if (n < 0 || n > PY_SSIZE_T_MAX / (Py_ssize_t)(2 * sizeof(int32_t))) return PyErr_NoMemory();
  Py_ssize_t nb = (n + ((Py_ssize_t)1 << MAP_BLOCK_BITS) - 1) >> MAP_BLOCK_BITS;
  int wide = 0;
  for (Py_ssize_t k = 0; k < nb && !wide; k++) {
    Py_ssize_t a = k << MAP_BLOCK_BITS, e = a + ((Py_ssize_t)1 << MAP_BLOCK_BITS) < n ? a + ((Py_ssize_t)1 << MAP_BLOCK_BITS) : n;
    int32_t lo = places[a], hi = places[a];
    for (Py_ssize_t i = a + 1; i < e; i++) {
      if (places[i] < lo) lo = places[i];
      if (places[i] > hi) hi = places[i];
    }
    if ((int64_t)hi - (int64_t)lo > 0xFFFF) wide = 1;
  }
  Py_ssize_t size = wide ? n * (Py_ssize_t)sizeof(int32_t) : nb * (Py_ssize_t)sizeof(int32_t) + n * (Py_ssize_t)sizeof(uint16_t);
  PyObject *data = PyBytes_FromStringAndSize(NULL, size);
  if (!data) return NULL;
  char *b = PyBytes_AsString(data); /* (a new bytes object, filled here before anyone sees it) */
  if (wide) {
    memcpy(b, places, (size_t)n * sizeof(int32_t));
  } else {
    for (Py_ssize_t k = 0; k < nb; k++) {
      Py_ssize_t a = k << MAP_BLOCK_BITS, e = a + ((Py_ssize_t)1 << MAP_BLOCK_BITS) < n ? a + ((Py_ssize_t)1 << MAP_BLOCK_BITS) : n;
      int32_t lo = places[a];
      for (Py_ssize_t i = a + 1; i < e; i++)
        if (places[i] < lo) lo = places[i];
      memcpy(b + (size_t)k * sizeof(int32_t), &lo, sizeof lo);
      for (Py_ssize_t i = a; i < e; i++) {
        uint16_t d = (uint16_t)(places[i] - lo);
        memcpy(b + (size_t)nb * sizeof(int32_t) + (size_t)i * sizeof(uint16_t), &d, sizeof d);
      }
    }
  }
  allocfunc alloc = (allocfunc)PyType_GetSlot((PyTypeObject *)Map_type, Py_tp_alloc);
  MapObject *m = (MapObject *)alloc((PyTypeObject *)Map_type, 0);
  if (!m) {
    Py_DECREF(data);
    return NULL;
  }
  m->data = data;
  m->n = n;
  m->nb = nb;
  m->wide = wide;
  return (PyObject *)m;
}

/* at[i] = map[at[i]] for every i < n (each at[i] a place of the map, checked by the caller): 0, or -1 with an
 * exception set */
static int map_take(PyObject *map, int32_t *at, Py_ssize_t n) {
  MapObject *m = (MapObject *)map;
  const char *b = PyBytes_AsString(m->data);
  if (!b) return -1;
  for (Py_ssize_t i = 0; i < n; i++) {
    Py_ssize_t x = at[i];
    if (x < 0 || x >= m->n) {
      PyErr_SetString(PyExc_SystemError, "_core: a place outside its map");
      return -1;
    }
    int32_t v;
    if (m->wide) {
      memcpy(&v, b + (size_t)x * sizeof(int32_t), sizeof v);
    } else {
      uint16_t d;
      memcpy(&v, b + (size_t)(x >> MAP_BLOCK_BITS) * sizeof(int32_t), sizeof v);
      memcpy(&d, b + (size_t)m->nb * sizeof(int32_t) + (size_t)x * sizeof(uint16_t), sizeof d);
      v += (int32_t)d;
    }
    at[i] = v;
  }
  return 0;
}

/* The readings of t[start:stop] appended to list: (reading, map, core_a, core_b) with places in the whole text, or
 * (reading, map) when whole. A map is a Map (map_of). */
static int put_readings(const cp_t *t, Py_ssize_t start, Py_ssize_t stop, int whole, Py_ssize_t ca, Py_ssize_t cb, PyObject *list,
                        int taken) {
  Rds d = {0};
  if (readings_of(t + start, stop - start, start, &d, taken) < 0) {
    rds_free(&d);
    return -1;
  }
  int rc = 0;
  for (Py_ssize_t k = 1; k < d.n && rc == 0; k++) {
    Rd *r = &d.r[k];
    PyObject *m = r->map;
    Py_INCREF(m);
    PyObject *item = NULL;
    if (m) item = whole ? PyTuple_Pack(2, r->str, m) : Py_BuildValue("(OOnn)", r->str, m, ca, cb);
    Py_XDECREF(m);
    if (!item || PyList_Append(list, item) < 0) rc = -1;
    Py_XDECREF(item);
  }
  rds_free(&d);
  return rc;
}

/* readings(text, reach) -> list: escaped_readings without the text and the arrays (see _vault.py) */
PyObject *search_readings(PyObject *mod, PyObject *args) {
  (void)mod;
  PyObject *text, *reach_obj;
  if (!PyArg_ParseTuple(args, "UO:readings", &text, &reach_obj)) return NULL;
  Py_ssize_t reach = -1;
  if (reach_obj != Py_None) {
    reach = PyLong_AsSsize_t(reach_obj);
    if (reach == -1 && PyErr_Occurred()) return NULL;
    if (reach < 0) reach = 0; /* (range() of a negative number is empty: no step) */
  }
  Py_ssize_t n = PyUnicode_GetLength(text);
  if (n < 0) return NULL;
  if (n > MAX_PLACE) {
    PyErr_SetString(PyExc_OverflowError, "_core.readings: text too long for int32 places");
    return NULL;
  }
  PyObject *list = PyList_New(0);
  if (!list) return NULL;
  if (n == 0) return list;
  int taken = scratch_take(), t_own = 0;
  cp_t *t = ucs4_in(taken, 0, text, n, &t_own);
  if (!t) {
    scratch_give(taken);
    Py_DECREF(list);
    return NULL;
  }
  narrow(t, n);
  int any = 0;
  for (Py_ssize_t i = 0; i < n && !any; i++) any = is_sign(t[i]);
  int rc = 0;
  if (!any) {
    /* nothing to read */
  } else if (reach < 0) {
    rc = put_readings(t, 0, n, 1, 0, 0, list, taken);
  } else {
    /* _changed_parts */
    Py_ssize_t *pa = NULL, pn = 0, pcap = 0;
    Py_ssize_t i = 0;
    while (i < n && rc == 0) {
      if (!is_sign(t[i])) {
        i++;
        continue;
      }
      Py_ssize_t a = i;
      int wide = 0;
      while (i < n && is_sign(t[i])) {
        if (t[i] != '+') wide = 1;
        i++;
      }
      Py_ssize_t b = i + (wide ? ESCAPE_REACH : 0);
      if (b > n) b = n;
      if (pn && a <= pa[2 * pn - 1]) {
        if (b > pa[2 * pn - 1]) pa[2 * pn - 1] = b;
      } else {
        if (grow((void **)&pa, &pcap, 2 * pn, 2, sizeof(Py_ssize_t)) < 0) {
          rc = -1;
          break;
        }
        pa[2 * pn] = a;
        pa[2 * pn + 1] = b;
        pn++;
      }
    }
    Py_ssize_t p = 0, floor = 0;
    while (rc == 0 && p < pn) {
      Py_ssize_t j = p;
      while (j + 1 < pn && (pa[2 * (j + 1) + 1] - pa[2 * p] <= PART_LENGTH || step_over(t, n, pa[2 * j + 1], reach, 0) >= pa[2 * (j + 1)])) j++;
      Py_ssize_t ca = pa[2 * p], cb = pa[2 * j + 1];
      Py_ssize_t start = number_start(t, n, step_over(t, n, ca, reach, 1), floor);
      Py_ssize_t ceil = j + 1 < pn ? (cb > pa[2 * (j + 1)] ? cb : pa[2 * (j + 1)]) : n;
      Py_ssize_t stop = number_end(t, n, step_over(t, n, cb, reach, 0), ceil);
      if (stop < start) stop = start;
      rc = put_readings(t, start, stop, 0, ca, cb, list, taken);
      floor = start;
      p = j + 1;
    }
    PyMem_Free(pa);
  }
  drop(t, t_own);
  scratch_give(taken);
  if (rc < 0) {
    Py_DECREF(list);
    return NULL;
  }
  return list;
}

#define SPACE_CHUNK 65536 /* characters of a text read at once by space_reading */

/* text[a:b] as UCS-4 into buf (room for b - a characters): 0, or -1 with an exception set */
static int read_chunk(PyObject *text, Py_ssize_t a, Py_ssize_t b, cp_t *buf) {
  PyObject *sub = PyUnicode_Substring(text, a, b);
  if (!sub) return -1;
  cp_t *r = b > a ? PyUnicode_AsUCS4(sub, buf, b - a, 0) : buf;
  Py_DECREF(sub);
  return r ? 0 : -1;
}

/* space_reading(text) -> None | (reading, map: a Map of its places): _space_reading in _vault.py,
 * every run of white space as one space (a run that is one ASCII space already stays); None when nothing changed */
PyObject *search_space_reading(PyObject *mod, PyObject *args) {
  (void)mod;
  PyObject *text;
  if (!PyArg_ParseTuple(args, "U:space_reading", &text)) return NULL;
  Py_ssize_t n = PyUnicode_GetLength(text);
  if (n < 0) return NULL;
  if (n > MAX_PLACE) {
    PyErr_SetString(PyExc_OverflowError, "_core.space_reading: text too long for int32 places");
    return NULL;
  }
  if (n == 0) Py_RETURN_NONE;
  /* The text is read in chunks, twice: first how long the reading is, its largest code point and whether a run of
   * white space other than one ASCII space is in it (none: nothing is made, None); then the reading and its map are
   * written once at their size (one byte a character when every one is below U+0100). Every character keeps its place
   * and each run of white space is one space at the place of the run's first character, as _space_reading has it. */
  int taken = scratch_take(), buf_own = 0, out_own = 0;
  Py_ssize_t cn = n < SPACE_CHUNK ? n : SPACE_CHUNK;
  cp_t *buf = scratch_get(taken, 0, (size_t)cn * sizeof(cp_t), &buf_own);
  if (!buf) {
    scratch_give(taken);
    return NULL;
  }
  PyObject *result = NULL, *map = NULL;
  void *out = NULL;
  Py_ssize_t out_len = 0, run = 0;
  cp_t maxc = 0, first = 0;
  int changed = 0, failed = 0;
  for (Py_ssize_t a = 0; a < n && !failed; a += cn) {
    Py_ssize_t b = a + cn < n ? a + cn : n;
    if (read_chunk(text, a, b, buf) < 0) {
      failed = 1;
      break;
    }
    for (Py_ssize_t i = 0; i < b - a; i++) {
      cp_t c = buf[i];
      if (is_space(c)) {
        if (run++ == 0) first = c;
        continue;
      }
      if (run) {
        out_len++;
        if (maxc < ' ') maxc = ' ';
        if (run != 1 || first != ' ') changed = 1;
        run = 0;
      }
      out_len++;
      if (c > maxc) maxc = c;
    }
  }
  if (!failed && run) {
    out_len++;
    if (maxc < ' ') maxc = ' ';
    if (run != 1 || first != ' ') changed = 1;
  }
  if (failed) goto done;
  if (!changed) {
    result = Py_None;
    Py_INCREF(result);
    goto done;
  }
  int narrow8 = maxc < 0x100;
  map = PyBytes_FromStringAndSize(NULL, (out_len + 1) * (Py_ssize_t)sizeof(int32_t));
  out = map ? scratch_get(taken, 2, (size_t)(out_len > 0 ? out_len : 1) * (narrow8 ? 1 : sizeof(cp_t)), &out_own) : NULL;
  if (!map || !out) goto done;
  {
    int32_t *mp = (int32_t *)PyBytes_AsString(map); /* (a new bytes object, filled here before anyone sees it) */
    Py_ssize_t k = 0, run_start = 0;
    run = 0;
    for (Py_ssize_t a = 0; a < n && !failed; a += cn) {
      Py_ssize_t b = a + cn < n ? a + cn : n;
      if (read_chunk(text, a, b, buf) < 0) {
        failed = 1;
        break;
      }
      for (Py_ssize_t i = 0; i < b - a; i++) {
        cp_t c = buf[i];
        if (is_space(c)) {
          if (run++ == 0) run_start = a + i;
          continue;
        }
        if (run) {
          if (narrow8) ((uint8_t *)out)[k] = ' ';
          else ((cp_t *)out)[k] = ' ';
          mp[k++] = (int32_t)run_start;
          run = 0;
        }
        if (narrow8) ((uint8_t *)out)[k] = (uint8_t)c;
        else ((cp_t *)out)[k] = c;
        mp[k++] = (int32_t)(a + i);
      }
    }
    if (failed) goto done;
    if (run) {
      if (narrow8) ((uint8_t *)out)[k] = ' ';
      else ((cp_t *)out)[k] = ' ';
      mp[k++] = (int32_t)run_start;
    }
    if (k != out_len) {
      PyErr_SetString(PyExc_SystemError, "_core.space_reading: the text changed while it was read");
      goto done;
    }
    mp[k] = (int32_t)n;
    PyObject *s = narrow8 ? PyUnicode_DecodeLatin1((const char *)out, out_len, NULL) : unicode_of((const cp_t *)out, out_len);
    PyObject *m = s ? map_of(mp, out_len + 1) : NULL;
    if (s && m) result = PyTuple_Pack(2, s, m);
    Py_XDECREF(s);
    Py_XDECREF(m);
  }
done:
  Py_XDECREF(map);
  drop(out, out_own);
  drop(buf, buf_own);
  scratch_give(taken);
  return result;
}

/* first_past(ranges, a) -> i: the first i with ranges[i][1] > a, scanning from 0 as the loop of _with_known_ranges in
 * _redactor.py does (len(ranges) when there is none). Items are compared as Python compares them. */
PyObject *search_first_past(PyObject *mod, PyObject *args) {
  (void)mod;
  PyObject *ranges, *a;
  if (!PyArg_ParseTuple(args, "O!O:first_past", &PyList_Type, &ranges, &a)) return NULL;
  long long av = 0;
  int overflow = 0, fast = PyLong_Check(a);
  if (fast) {
    av = PyLong_AsLongLongAndOverflow(a, &overflow);
    if (av == -1 && PyErr_Occurred()) return NULL;
    if (overflow) fast = 0;
  }
  Py_ssize_t n = PyList_Size(ranges);
  if (n < 0) return NULL;
  Py_ssize_t i = 0;
  for (; i < n; i++) {
    PyObject *item = PyList_GetItem(ranges, i); /* borrowed */
    if (!item) return NULL;
    PyObject *end = PySequence_GetItem(item, 1); /* new */
    if (!end) return NULL;
    int le;
    if (fast && PyLong_Check(end)) {
      int ov = 0;
      long long ev = PyLong_AsLongLongAndOverflow(end, &ov);
      if (ev == -1 && PyErr_Occurred()) {
        Py_DECREF(end);
        return NULL;
      }
      le = ov ? PyObject_RichCompareBool(end, a, Py_LE) : ev <= av;
    } else {
      le = PyObject_RichCompareBool(end, a, Py_LE);
    }
    Py_DECREF(end);
    if (le < 0) return NULL;
    if (!le) break;
    /* (the list may have changed under a comparison that ran Python code: read its size again) */
    n = PyList_Size(ranges);
  }
  return PyLong_FromSsize_t(i);
}

/* ---- the search index (_Trie) --------------------------------------------------------------------------------- */

#define TRIE_DEPTH 32

typedef struct {
  int32_t id;   /* a spelling's id; ~id for a long one */
  int32_t next; /* the next entry of the same node, -1 at the end */
} End;

typedef struct {
  PyObject_HEAD
  /* transitions: open addressing on (node, character) */
  uint64_t *keys; /* (node + 1) << 21 | character; 0 empty */
  int32_t *vals;
  Py_ssize_t nslots, used;
  /* per node: the first and last of its entries, -1 none */
  int32_t *head, *tail;
  Py_ssize_t nodes, ncap;
  End *ends;
  Py_ssize_t nends, ecap;
  Py_ssize_t count; /* spellings added */
  /* places: the slot of each id met in the walk under way, -1 for none (every slot is -1 again when a walk ends), so
   * that a walk costs what it finds, not the number of spellings */
  int32_t *slot;
  Py_ssize_t nslot, slotcap;
} TrieObject;

static uint64_t mix(uint64_t k) {
  k ^= k >> 33;
  k *= 0xff51afd7ed558ccdULL;
  k ^= k >> 33;
  return k;
}

static int32_t trie_child(const TrieObject *tr, int32_t node, cp_t c) {
  if (!tr->nslots) return -1;
  uint64_t key = ((uint64_t)(node + 1) << 21) | (uint64_t)c;
  Py_ssize_t k = (Py_ssize_t)(mix(key) & (uint64_t)(tr->nslots - 1));
  for (;;) {
    uint64_t x = tr->keys[k];
    if (x == key) return tr->vals[k];
    if (x == 0) return -1;
    k = (k + 1) & (tr->nslots - 1);
  }
}

/* The first table: 64 slots (a power of two). Until the first 1.7.3 rc it was 1,024 (12 KiB per trie, four per vault):
 * a vault held about 22 KiB more than it needed before it learned enough values to fill them */
#define TRIE_FIRST_SLOTS 64

static int trie_rehash(TrieObject *tr) {
  Py_ssize_t ns = tr->nslots ? tr->nslots * 2 : TRIE_FIRST_SLOTS;
  if (ns > PY_SSIZE_T_MAX / 16) {
    PyErr_NoMemory();
    return -1;
  }
  /* PyMem_Calloc is not in the limited API of 3.9 (the cp39 abi3 wheel is built with its headers): allocate, then zero */
  if ((size_t)ns > SIZE_MAX / sizeof(uint64_t)) {
    PyErr_NoMemory();
    return -1;
  }
  uint64_t *keys = PyMem_Malloc((size_t)ns * sizeof(uint64_t));
  int32_t *vals = PyMem_Malloc((size_t)ns * sizeof(int32_t));
  if (!keys || !vals) {
    PyMem_Free(keys);
    PyMem_Free(vals);
    PyErr_NoMemory();
    return -1;
  }
  memset(keys, 0, (size_t)ns * sizeof(uint64_t));
  for (Py_ssize_t i = 0; i < tr->nslots; i++) {
    uint64_t x = tr->keys[i];
    if (!x) continue;
    Py_ssize_t k = (Py_ssize_t)(mix(x) & (uint64_t)(ns - 1));
    while (keys[k]) k = (k + 1) & (ns - 1);
    keys[k] = x;
    vals[k] = tr->vals[i];
  }
  PyMem_Free(tr->keys);
  PyMem_Free(tr->vals);
  tr->keys = keys;
  tr->vals = vals;
  tr->nslots = ns;
  return 0;
}

static int32_t trie_new_node(TrieObject *tr) {
  if (tr->nodes >= INT32_MAX - 1) {
    PyErr_NoMemory();
    return -1;
  }
  Py_ssize_t c1 = tr->ncap, c2 = tr->ncap;
  if (grow((void **)&tr->head, &c1, tr->nodes, 1, sizeof(int32_t)) < 0 || grow((void **)&tr->tail, &c2, tr->nodes, 1, sizeof(int32_t)) < 0)
    return -1;
  tr->ncap = c1 < c2 ? c1 : c2;
  tr->head[tr->nodes] = -1;
  tr->tail[tr->nodes] = -1;
  return (int32_t)tr->nodes++;
}

static int32_t trie_step(TrieObject *tr, int32_t node, cp_t c) {
  int32_t x = trie_child(tr, node, c);
  if (x >= 0) return x;
  if ((tr->used + 1) * 2 > tr->nslots && trie_rehash(tr) < 0) return -1;
  int32_t nn = trie_new_node(tr);
  if (nn < 0) return -1;
  uint64_t key = ((uint64_t)(node + 1) << 21) | (uint64_t)c;
  Py_ssize_t k = (Py_ssize_t)(mix(key) & (uint64_t)(tr->nslots - 1));
  while (tr->keys[k]) k = (k + 1) & (tr->nslots - 1);
  tr->keys[k] = key;
  tr->vals[k] = nn;
  tr->used++;
  return nn;
}

static PyObject *Trie_new(PyTypeObject *type, PyObject *args, PyObject *kwargs) {
  if (!PyArg_ParseTuple(args, ":Trie") || (kwargs && PyObject_Length(kwargs) > 0)) {
    if (!PyErr_Occurred()) PyErr_SetString(PyExc_TypeError, "Trie() takes no arguments");
    return NULL;
  }
  allocfunc alloc = (allocfunc)PyType_GetSlot(type, Py_tp_alloc);
  TrieObject *self = (TrieObject *)alloc(type, 0);
  if (!self) return NULL;
  /* (tp_alloc zeroes the object) */
  if (trie_new_node(self) < 0) {
    Py_DECREF(self);
    return NULL;
  }
  return (PyObject *)self;
}

static void Trie_dealloc(PyObject *o) {
  TrieObject *tr = (TrieObject *)o;
  PyMem_Free(tr->keys);
  PyMem_Free(tr->vals);
  PyMem_Free(tr->head);
  PyMem_Free(tr->tail);
  PyMem_Free(tr->ends);
  PyMem_Free(tr->slot);
  PyTypeObject *type = Py_TYPE(o);
  freefunc f = (freefunc)PyType_GetSlot(type, Py_tp_free);
  f(o);
  Py_DECREF(type);
}

#ifdef Py_GIL_DISABLED
#define GUARD_BEGIN(o) Py_BEGIN_CRITICAL_SECTION(o)
#define GUARD_END() Py_END_CRITICAL_SECTION()
#else
#define GUARD_BEGIN(o) {
#define GUARD_END() }
#endif

/* add(spelling) -> id: as _Trie.add */
static PyObject *Trie_add(PyObject *o, PyObject *args) {
  TrieObject *tr = (TrieObject *)o;
  PyObject *s;
  if (!PyArg_ParseTuple(args, "U:add", &s)) return NULL;
  Py_ssize_t n = PyUnicode_GetLength(s);
  if (n < 0) return NULL;
  cp_t *t = n ? PyUnicode_AsUCS4Copy(s) : NULL;
  if (n && !t) return NULL;
  Py_ssize_t id = -1;
  int failed = 0;
  GUARD_BEGIN(o)
  if (tr->count >= INT32_MAX - 1) {
    PyErr_SetString(PyExc_OverflowError, "Trie: too many spellings");
    failed = 1;
  } else {
    int32_t node = 0;
    Py_ssize_t depth = n < TRIE_DEPTH ? n : TRIE_DEPTH;
    for (Py_ssize_t i = 0; i < depth && !failed; i++) {
      node = trie_step(tr, node, t[i]);
      if (node < 0) failed = 1;
    }
    if (!failed && grow((void **)&tr->ends, &tr->ecap, tr->nends, 1, sizeof(End)) < 0) failed = 1;
    if (!failed) {
      id = tr->count;
      int32_t e = (int32_t)tr->nends++;
      tr->ends[e].id = n > TRIE_DEPTH ? ~(int32_t)id : (int32_t)id;
      tr->ends[e].next = -1;
      if (tr->tail[node] >= 0)
        tr->ends[tr->tail[node]].next = e;
      else
        tr->head[node] = e;
      tr->tail[node] = e;
      tr->count++;
    }
  }
  GUARD_END()
  PyMem_Free(t);
  if (failed) return NULL;
  return PyLong_FromSsize_t(id);
}

/* places of one id: positions in order, and where in the order of first places the id stands */
typedef struct {
  int32_t *at;
  Py_ssize_t n, cap;
} Places;

/* places(text, limit) -> (places, long): the walks of _Trie._walk, as two dicts by id in the order of their first
 * place, each list in order: the short spellings of an id below limit, and the long ones (to be confirmed) */
static PyObject *Trie_places(PyObject *o, PyObject *args) {
  TrieObject *tr = (TrieObject *)o;
  PyObject *s;
  Py_ssize_t limit;
  if (!PyArg_ParseTuple(args, "Un:places", &s, &limit)) return NULL;
  Py_ssize_t n = PyUnicode_GetLength(s);
  if (n < 0) return NULL;
  if (n > MAX_PLACE) {
    PyErr_SetString(PyExc_OverflowError, "Trie.places: text too long for int32 places");
    return NULL;
  }
  /* (the text is read in chunks, each with the TRIE_DEPTH characters after it that a walk from its last place can
   * reach: no copy of the whole text) */
  int taken = scratch_take(), t_own = 0;
  Py_ssize_t cn = n < SPACE_CHUNK ? n : SPACE_CHUNK;
  cp_t *t = scratch_get(taken, 0, (size_t)(cn + TRIE_DEPTH) * sizeof(cp_t), &t_own);
  if (!t) {
    scratch_give(taken);
    return NULL;
  }
  Places *per = NULL;    /* by slot: the places of the slot's id */
  int32_t *order = NULL; /* by slot: the id (~id for a long one), in the order of first places */
  Py_ssize_t norder = 0, ocap = 0, pcap = 0, nid = 0;
  int failed = 0;
  GUARD_BEGIN(o)
  nid = limit < tr->count ? (limit < 0 ? 0 : limit) : tr->count;
  if (nid > tr->nslot) {
    Py_ssize_t had = tr->nslot;
    if (grow((void **)&tr->slot, &tr->slotcap, had, nid - had, sizeof(int32_t)) < 0) {
      failed = 1;
    } else {
      for (Py_ssize_t k = had; k < nid; k++) tr->slot[k] = -1;
      tr->nslot = nid;
    }
  }
  Py_ssize_t ca = 0, ce = 0; /* the chunk in t: text[ca:ce] */
  for (Py_ssize_t i = 0; i < n && !failed && nid > 0; i++) {
    if (i >= ca + cn || i == 0) {
      ca = i;
      ce = ca + cn + TRIE_DEPTH < n ? ca + cn + TRIE_DEPTH : n;
      if (read_chunk(s, ca, ce, t) < 0) {
        failed = 1;
        break;
      }
    }
    int32_t node = trie_child(tr, 0, t[i - ca]);
    Py_ssize_t j = i + 1;
    while (node >= 0 && !failed) {
      for (int32_t e = tr->head[node]; e >= 0; e = tr->ends[e].next) {
        int32_t x = tr->ends[e].id;
        int32_t id = x >= 0 ? x : ~x;
        if (id >= nid) continue;
        int32_t sl = tr->slot[id];
        if (sl < 0) {
          if (norder >= INT32_MAX || grow((void **)&order, &ocap, norder, 1, sizeof(int32_t)) < 0 ||
              grow((void **)&per, &pcap, norder, 1, sizeof(Places)) < 0) {
            if (!PyErr_Occurred()) PyErr_NoMemory();
            failed = 1;
            break;
          }
          sl = (int32_t)norder;
          per[sl] = (Places){NULL, 0, 0};
          order[norder++] = x;
          tr->slot[id] = sl;
        }
        Places *p = &per[sl];
        if (grow((void **)&p->at, &p->cap, p->n, 1, sizeof(int32_t)) < 0) {
          failed = 1;
          break;
        }
        p->at[p->n++] = (int32_t)i;
      }
      if (j >= n) break;
      if (j >= ce) {
        /* (a walk deeper than the trie: there is none, the depth is at most TRIE_DEPTH) */
        PyErr_SetString(PyExc_SystemError, "Trie.places: a walk past its chunk");
        failed = 1;
        break;
      }
      node = trie_child(tr, node, t[j - ca]);
      j++;
    }
  }
  /* every slot met is -1 again, for the next walk */
  for (Py_ssize_t k = 0; k < norder; k++) {
    int32_t x = order[k];
    tr->slot[x >= 0 ? x : ~x] = -1;
  }
  GUARD_END()
  drop(t, t_own);
  scratch_give(taken);
  PyObject *out = NULL, *lng = NULL, *result = NULL;
  if (!failed) {
    out = PyDict_New();
    lng = PyDict_New();
    if (!out || !lng) failed = 1;
  }
  for (Py_ssize_t k = 0; k < norder && !failed; k++) {
    int32_t x = order[k];
    int32_t id = x >= 0 ? x : ~x;
    Places *p = &per[k];
    PyObject *list = PyList_New(p->n);
    if (!list) {
      failed = 1;
      break;
    }
    for (Py_ssize_t q = 0; q < p->n; q++) {
      PyObject *v = PyLong_FromLong(p->at[q]);
      if (!v) {
        failed = 1;
        break;
      }
      PyList_SetItem(list, q, v);
    }
    PyObject *key = failed ? NULL : PyLong_FromLong(id);
    if (!key || PyDict_SetItem(x >= 0 ? out : lng, key, list) < 0) failed = 1;
    Py_XDECREF(key);
    Py_DECREF(list);
  }
  if (!failed) result = PyTuple_Pack(2, out, lng);
  Py_XDECREF(out);
  Py_XDECREF(lng);
  for (Py_ssize_t k = 0; k < norder; k++) PyMem_Free(per[k].at);
  PyMem_Free(per);
  PyMem_Free(order);
  return result;
}

static PyObject *Trie_len(PyObject *o, PyObject *args) {
  (void)args;
  return PyLong_FromSsize_t(((TrieObject *)o)->count);
}

static PyMethodDef Trie_methods[] = {
    {"add", Trie_add, METH_VARARGS, "add(spelling) -> id"},
    {"places", Trie_places, METH_VARARGS, "places(text, limit) -> (places by id, long places by id)"},
    {"count", Trie_len, METH_NOARGS, "count() -> spellings added"},
    {NULL, NULL, 0, NULL},
};

static PyType_Slot Trie_slots[] = {
    {Py_tp_new, Trie_new},
    {Py_tp_dealloc, Trie_dealloc},
    {Py_tp_methods, Trie_methods},
    {Py_tp_doc, "The search index of a vault (see _Trie in _vault.py)."},
    {0, NULL},
};

static PyType_Spec Trie_spec = {"newmean_pii._core.Trie", sizeof(TrieObject), 0, Py_TPFLAGS_DEFAULT, Trie_slots};

int search_exec(PyObject *mod) {
  PyObject *type = PyType_FromSpec(&Trie_spec);
  if (!type || PyModule_AddObject(mod, "Trie", type) < 0) {
    Py_XDECREF(type);
    return -1;
  }
  PyObject *map_type = PyType_FromSpec(&Map_spec);
  if (!map_type) return -1;
  Py_INCREF(map_type);
  if (PyModule_AddObject(mod, "Map", map_type) < 0) {
    Py_DECREF(map_type);
    Py_DECREF(map_type);
    return -1;
  }
  /* (one reference stays here for map_of; a module made again replaces it) */
  Py_XDECREF(Map_type);
  Map_type = map_type;
  return 0;
}
