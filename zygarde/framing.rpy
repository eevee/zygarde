label zygarde_call(sim, next_label, *args, **kwargs):
    $ sim.freeze = True
    call expression next_label pass (*args, **kwargs)
    $ sim.freeze = False
    return
