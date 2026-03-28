screen zygarde_run(sim):
    # FIXME? i don't want arrow keys to do like, quick menu navigation, but i still want them
    # clickable?
    modal True

    add zygarde.Runner(sim):
        id 'zygarde.Runner'


# XXX i don't think this is a good idea actually.  it risks clogging the call
# stack in an un-obvious way, and it doesn't really get you anything over
# ending the paths with another call to `zygame.run()` rather than `return`
label zygarde_advance(zygame):
    while True:
        call screen zygarde_run(zygame)
        if _return is None:
            jump .break
        else:
            call expression _return from _zygarde__zygarde_advance
label .break:
    return
