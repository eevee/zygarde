label zygarde_call(sim, next_label, *args, **kwargs):
    $ sim.freeze = True
    call expression next_label pass (*args, **kwargs) from _zygarde__zygarde_call
    $ sim.freeze = False
    return
