"""Map renderer.  This is the "glue" that plugs the game world into Ren'Py."""

"""renpy
init -100 python in zygarde:
"""
import pygame_sdl2 as pygame

class Renderer(renpy.Displayable):
    last_st = 0

    def __init__(self, sim, **properties):
        super().__init__(**properties)

        self.sim = sim

    def render(self, width, height, st, at):
        renpy.redraw(self, 0)

        self.sim.update_camera(width, height)
        cx = int(self.sim.camera.x + 0.5)
        cy = int(self.sim.camera.y + 0.5)

        r = renpy.Render(width, height)
        for thing, x, y in self.sim.get_displayables():
            r.subpixel_blit(renpy.render(thing, width, height, st, at), (x - cx, y - cy))
        return r


class Runner(renpy.Displayable):
    focusable = True  # we need kb events!
    # XXX wait, DO we need kb events, or should something outside listen for us and use keybinds...?

    last_st = 0
    move_up = 0
    move_down = 0
    move_right = 0
    move_left = 0

    def __init__(self, sim, **properties):
        super().__init__(**properties)

        self.sim = sim
        sim.set_renderer(self)  # XXX ehh

    def render(self, width, height, st, at):
        self.sim.player.decide_walk(
            self.move_left + self.move_right, self.move_up + self.move_down)

        # TODO probably update from a time event?  do we get those?  seems like no
        if self.last_st is None:
            self.sim.update(0)
        else:
            self.sim.update(st - self.last_st)
        self.last_st = st
        renpy.redraw(self, 0)

        return renpy.Render(width, height)

    def event(self, ev, x, y, st):
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_RIGHT:
                self.move_right = 1
            elif ev.key == pygame.K_LEFT:
                self.move_left = -1
            elif ev.key == pygame.K_UP:
                self.move_up = -1
            elif ev.key == pygame.K_DOWN:
                self.move_down = 1
        elif ev.type == pygame.KEYUP:
            if ev.key == pygame.K_RIGHT:
                self.move_right = 0
            elif ev.key == pygame.K_LEFT:
                self.move_left = 0
            elif ev.key == pygame.K_UP:
                self.move_up = 0
            elif ev.key == pygame.K_DOWN:
                self.move_down = 0
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_SPACE:
            self.sim.player.decide_interact()
        return None
