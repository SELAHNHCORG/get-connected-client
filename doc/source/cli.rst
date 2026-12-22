Command Line Interface
=======================

The ``galaxy`` command has one sub-app per resource. Run ``galaxy --help``
or ``galaxy <resource> --help`` for the full, current option list for any
command -- this page is an index, not a replacement for ``--help``. The
command reference below is rendered directly from the live application with
`sphinxcontrib-typer <https://sphinxcontrib-typer.readthedocs.io/>`_, so it
can never drift out of sync with the actual CLI.

Global options
--------------

These apply to every sub-command and must be given before the sub-app name
(e.g. ``galaxy --json needs list``):

``--api-key TEXT``
    The site API key, used to log in. Falls back to ``GALAXY_API_KEY``. It
    does not authenticate requests on its own -- see :doc:`configuration`.

``--token TEXT``
    The session token from ``galaxy auth login``, sent as
    ``Authorization: Bearer <token>``. Falls back to ``GALAXY_API_TOKEN``.

``--url TEXT``
    Server URL or alias (``us1``, ``us2``, ``ca``). Falls back to
    ``GALAXY_API_URL``.

``--read-only``
    Block all writes for this invocation. See :doc:`configuration`.

``--format [table|json]``
    How results are rendered: ``table`` (the default) for a formatted rich
    table, ``json`` for raw JSON -- for scripting. Falls back to
    ``GALAXY_FORMAT``, so a session that always wants JSON can export it
    once instead of repeating the flag. The value is case-insensitive on
    both the flag and the environment variable.

``--json``
    Shorthand for ``--format json``. The two are interchangeable; giving
    both is only an error when they disagree
    (``--json --format table`` is refused rather than silently resolved).

``--yes`` / ``-y``
    Skip the "are you sure?" prompt shown before every write.

``--debug``
    Show full tracebacks instead of a one-line error message.

``--version``
    Print the installed version and exit.

Command tree
------------

``config`` -- inspect the resolved configuration
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:config
   :prog: galaxy config
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

There is nothing to set or unset: settings come from the global flags, then
``GALAXY_API_KEY`` / ``GALAXY_API_TOKEN`` / ``GALAXY_API_URL`` /
``GALAXY_READ_ONLY`` / ``GALAXY_FORMAT``, then the defaults. See
:doc:`configuration`.

``auth`` -- credential exchange
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:auth
   :prog: galaxy auth
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``login`` is where every session starts, since the site key cannot
authenticate requests by itself.

``--export`` puts one shell-eval'able line on stdout and nothing else, so
the token can be adopted by the current shell without ever being written to
a file:

.. code-block:: bash

   eval "$(galaxy auth login --email you@example.org --export)"

Every other message, the password prompt included, goes to stderr -- which
is also why the password is always collected via a hidden prompt unless
``--password`` is given explicitly.

Without ``--export`` the token is printed in a table, wrapped in full
rather than truncated, and ``--json`` emits the whole login record for
scripting.

Both commands are blocked by ``--read-only`` -- see :doc:`configuration`.

``users`` -- manage users
~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:users
   :prog: galaxy users
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``agencies`` -- manage agencies
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:agencies
   :prog: galaxy agencies
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``needs`` -- manage needs
~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:needs
   :prog: galaxy needs
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``events`` -- manage events
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:events
   :prog: galaxy events
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``hours`` -- manage hour records
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:hours
   :prog: galaxy hours
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

Copying hours between users
^^^^^^^^^^^^^^^^^^^^^^^^^^^

``galaxy hours copy SOURCE_USER TARGET_USER`` re-creates every hour of one
user on another -- for example when a volunteer has two accounts. The
source's hours are left alone, and denied hours are not copied. Run it with
``--dry-run`` first to see the plan; nothing is written. With ``--json`` one
object is printed on stdout: ``source_user``, ``target_user``,
``already_present`` and ``denied`` (ids), ``steps`` (with request bodies) and
``results`` (``null`` on a dry run or when there is nothing to copy,
otherwise one row per step). Without ``--yes`` the plan table
is shown on stderr before the confirmation prompt.

Each hour is copied one of three ways:

* **individual** -- an hour not logged against a need, copied as-is.
* **linked** -- a need hour where the target has also responded to that
  need; the copy is attached to the target's response.
* **standalone** -- a need hour where the target never responded to the
  need. The API refuses a need hour without a response, so the copy is a
  plain hour.

The API refuses hours linked to a response whose need is archived or canceled,
so such a linked copy fails and is reported.

Every copy keeps the source's description, cut to the 255 characters the
API accepts. A standalone copy's description
is ``Need: <need title> - <original description>``, or just
``Need: <need title>`` if the original had none. After a standalone copy is
created it is read back; a warning is printed if the server did not keep the
description, or if that could not be checked (neither counts as a failure).

Hours the target already has -- same start and hours (the status is
ignored, as the API may change it), with hours compared as numbers so ``3``
equals ``3.00`` -- are skipped, so running the
command again copies only what is missing. A failed hour doesn't stop the
rest; the command exits 1 if any failed.

Not copied: the end date (the server computes it from the start and hours),
source (copies are marked "Galaxy API Insert" by the server), parent, type
and original creation time.

``responses`` -- manage responses (need sign-ups)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:responses
   :prog: galaxy responses
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``teams`` -- manage teams
~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:teams
   :prog: galaxy teams
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``groups`` -- manage groups
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:groups
   :prog: galaxy groups
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``qualifications`` -- manage qualifications
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:qualifications
   :prog: galaxy qualifications
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``benchmarks`` -- manage benchmarks
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:benchmarks
   :prog: galaxy benchmarks
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``clusters``, ``causes``, ``interests``, ``impacts``, ``registration-questions``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Small, mostly read-only lookup endpoints:

.. typer:: get_connected_client.cli:app:clusters
   :prog: galaxy clusters
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

.. typer:: get_connected_client.cli:app:causes
   :prog: galaxy causes
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

.. typer:: get_connected_client.cli:app:interests
   :prog: galaxy interests
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

.. typer:: get_connected_client.cli:app:impacts
   :prog: galaxy impacts
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

.. typer:: get_connected_client.cli:app:registration-questions
   :prog: galaxy registration-questions
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

``reports`` -- aggregate answers the API will not compute
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. typer:: get_connected_client.cli:app:reports
   :prog: galaxy reports
   :show-nested:
   :make-sections:
   :preferred: svg
   :width: 100
   :convert-png: latex

Every command here only reads, so none of them prompts and all of them work
under ``--read-only``.

``attendance`` takes attendance from hour records: a volunteer counts as
having attended on every distinct date they logged time against the matched
needs, so two entries on one day are one program attended. The table adds a
1-based ``rank``, sorted by programs attended, then total hours, then name.

``--program`` matches needs whose title contains the given text,
case-insensitively: the ``/needs`` endpoint's own ``need_title`` filter is
tried first, and the full need list is scanned as a fallback when that returns
nothing. Both include inactive, archived and canceled needs. ``--need-id``
counts a need id exactly, skipping title resolution, and may be combined with
``--program``; at least one of the two is required.

``--full-scan`` trades completeness for speed: ``/hours`` has no need, user
or attendance-date filter, so the report pages through every hour record and
narrows client-side. By default a ``--start`` bound also sends
``since_created``, which skips the pages of hours logged before the period
and makes that scan far shorter -- but hours logged *before* the date they
were served would then be missed, so pass ``--full-scan`` when the report
must be exhaustive.

With ``--json`` the output is a single object with a ``needs`` key (what the
program name matched) and a ``rows`` key (the ranking), because which needs
were counted is half the answer.

.. code-block:: bash

   galaxy reports attendance --program "hollywood" --year 2026

Soft deletes
------------

Where the reference above says "a soft delete", the API marks the record
inactive rather than removing it, so it may reappear when listing with
``--show-inactive`` (where the endpoint supports that filter). That is what
the spec documents for the ``delete`` on ``users``, ``agencies``, ``needs``,
``events``, ``hours``, ``responses``, ``teams``, ``groups``,
``qualifications``, ``benchmarks`` and ``clusters``. It says nothing of the
sort about the ``remove-*``/``detach`` sub-commands, so do not assume those
are recoverable. Deleting an event is also only *mostly*
soft: the spec warns it permanently deletes that event's RSVPs.

Free-form fields with ``--data``
----------------------------------

Most ``create`` and ``update`` commands expose the common fields
(``--title``, ``--name``, and so on) as named options, plus a catch-all
``--data`` option that takes a JSON object of any further ``*_*`` fields the
endpoint accepts. Keys in ``--data`` win over the named options when both
set the same field.

``clusters create`` and ``clusters update`` are the exception: the endpoint
takes a name and nothing else, so they offer ``--name`` alone. Both print
every active cluster, which is what the API answers with.

.. _cli-updates-are-merged:

Updates send only what changes
------------------------------

Most of the API's ``PUT`` endpoints want their required fields every time,
whatever the record already holds, and keep the value of any field left
out. Sending only ``--data '{"user_notes": "..."}'`` on a user would be
answered with a 422 naming ``user_email``, ``user_fname``, ``user_lname``
and ``user_status`` as missing.

So every ``update`` command first fetches the record, takes the required
fields from it, adds the fields you named, and sends just those. The
confirmation prompt shows only what changes:

.. code-block:: text

   $ galaxy users update 8821 --data '{"user_notes": "Prefers mornings."}'
   About to write to the API: PUT /users/8821 (with the record's required fields)
   field        current   new
   user_notes   (none)    Prefers mornings.
   Proceed? [y/N]:

Long values are folded across as many lines as they take, never cut
short: you are approving exactly what will be sent.

If the body still lacks a field the API marks required -- because the
record did not carry it and you did not name it -- a warning naming those
fields is printed to stderr before the prompt, and under ``--yes`` too. A
required field that is blank on the record gets a similar warning. The
write is not blocked: the API is the authority, and its answer is shown as
usual.

If nothing you named differs from what the record already holds, nothing
is written: the command says so on stderr and exits 0. Naming no fields
at all does the same, without even fetching. Under ``--format json``
both cases print ``{"changes": []}`` on stdout, so a pipe still gets
parseable output.

``--replace`` skips the fetch and sends exactly the fields you gave. It
still warns about required fields that body lacks, and the API rejects a
body missing any. Use it when you already hold a complete body.

``--data`` may not set ``id``: the record is chosen by the ID argument.

.. _cli-hours-update-times:

Moving an hour
~~~~~~~~~~~~~~

The API does not adjust an hour's end time when its start or length
changes, so ``hours update`` works out the new end and sends it too:

* A new ``--start`` moves the end by the same amount.
* New ``--hours`` put the end that long after the start.
* If neither differs from the record, the end is left alone.

The prompt lists the new end with the other changes. Name
``hour_date_end`` in ``--data`` to set it yourself.

``--start`` takes a date, or a date and time as ``YYYY-MM-DD HH:MM[:SS]``,
without a time zone. Dates in ``--data`` are sent as you wrote them, and the
API does not check ``hour_date_start``. If the new end cannot be worked out,
a warning on stderr says it was left unchanged.

With ``--replace`` nothing is fetched, so the end is sent only when you give
both ``--start`` and ``--hours``.

What an update cannot change
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

* ``needs update`` cannot move a need to another agency or change its
  shifts; use ``needs add-shift`` and ``needs remove-shift``. Canceled
  needs are read-only, and archived ones accept only a new
  ``need_status``.
* ``groups update`` is refused for groups of type ``corp``.
* ``hours update`` cannot move an hour to another user, response or group.
* ``responses update`` changes the note, phone, waiver agreement and
  existing answers. To change the shift, delete the response and create a
  new one.
* ``agencies update`` takes ``agency_contacts`` as one comma-separated
  string, although it is returned as a list.
