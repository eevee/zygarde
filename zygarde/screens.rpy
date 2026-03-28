screen zygarde_run(sim):
    modal True

    add zygarde.Runner(sim):
        id 'zygarde.Runner'


label zygarde_advance(zygame):
    while True:
        call screen zygarde_run(zygame)
        if _return is None:
            jump .break
        else:
            call expression _return from _zygarde__zygarde_advance
label .break:
    return
