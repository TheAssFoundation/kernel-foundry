--facts: what a function decides on, touches and gives back
===========================================================

``smatch --facts`` writes down one line for every decision, write, call, array
index, followed pointer, piece of inline assembly and return of a function, with
the file and line that proves it. It only listens: no state is set, no warning
is printed, and the cross function database stays what it was. With
``--file-output`` the lines go to ``<file>.c.smatch.facts``.

A whole kernel::

	mkdir /tmp/claims
	smatch_scripts/test_kernel.sh --facts --facts-headers=/tmp/claims
	smatch_data/db/facts_db.py stats

That builds ``smatch_facts.sqlite``, a database of its own. Questions to it::

	smatch_data/db/facts_db.py inputs  ___ratelimit
	smatch_data/db/facts_db.py returns folio_referenced --smatch smatch_db.sqlite
	smatch_data/db/facts_db.py show    kstrtoull
	smatch_data/db/facts_db.py gaps    copy_process

Kinds
-----

============  =============================================================
compare       an input against a number; ``name=`` is the macro or enum
case          a label of a switch on an input
mask          the bits that are asked for, ``test_bit()`` included
truth         only zero or not zero matters
null-check    a pointer is asked for NULL
versus        an input against another input
index         an input indexes an array of this many entries
read          a field, a global or ``*pointer`` is read, with its type
followed      a pointer is followed; ``not-checked``: nothing before ruled NULL out
write         a field, a global or ``*param`` is changed; ``from=`` says by what
table         a constant a static table gives to a field
call          with its arguments: ``0:$->burst`` is a field of parameter 0
call-pointer  through a function pointer
asm           ``asm-write``: what it changes, ``asm-goto``: where it can jump
return        the expression, and in ``range`` what Smatch knows of it
return-value  each number the text can give back, also through a variable
function      the names of the parameters
============  =============================================================

``unseen`` in the last field
----------------------------

Smatch does not walk every path: a function can be too long, and a path can look
impossible because it hangs on a callback. When a function ends its source is
read once more without the flow, and what the first pass did not reach is
written down with the word ``unseen``. Such a line is what the code says, without
what Smatch would know about it.

Header functions
----------------

Smatch leaves out inline functions of headers that a file does not use. With
``--facts-headers=DIR`` their source is read too, each function once for the
whole run. ``DIR`` has to exist and be empty at the start. The ``function`` line
says ``source-only`` and the others ``source``: no ranges, everything else.

What it does not know
---------------------

A fact is what one function's text says at one place. It does not say that a
path can be taken, and ``return-value`` lists numbers, not every value: a
return whose expression is no number is in the ``return`` line only.
