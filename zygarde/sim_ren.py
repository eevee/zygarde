"""Game sim."""

"""renpy
init -100 python in zygarde:
"""
import math
import warnings
import weakref


class Actor:
    NAMED_ACTOR_TYPES = {}
    z = 0
    # For things off the ground.  Combines with y position for draw sorting
    altitude = 0
    sprite = None
    # A Ren'Py Transform that will be automatically applied to the displayable (so there's no need
    # to apply it from get_displayable()!)
    transform = None
    shapes = ()
    owner_map = None
    _key = None
    facing = 'right'

    interact_passthru = False
    never_slide = False

    def __init__(self, *, bundle=None):
        self.bundle = bundle

    def __init_subclass__(cls, *, name=None):
        if name is not None:
            if name in Actor.NAMED_ACTOR_TYPES:
                warnings.warn(f"Actor subclass {cls} overrides Actor subclass {Actor.NAMED_ACTOR_TYPES[name]} with the same name {name!r}")
            Actor.NAMED_ACTOR_TYPES[name] = cls

        super().__init_subclass__()

    # Pickle: Forget the map we're on, if any, since it's a weakref.
    # The map will attach us again once we're reloaded.
    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop('owner_map', None)
        return state

    def attach_to_map(self, owner_map):
        """Attach this actor to a map.  You may need to override this if, for example, your actor
        has multiple shapes and needs to add the extra ones to the map's collider.

        This method should ONLY perform bookkeeping, not any sort of game behavior like spawning
        other actors, as it may be called after unpickling!
        """
        self.owner_map = weakref.proxy(owner_map)
        for shape in self.shapes:
            self.owner_map.collider.add(shape, self)

    def detach_from_map(self, owner_map):
        """Detach this actor from a map.  This method should exactly reverse anything done in
        ``attach_to_map``.
        """
        for shape in self.shapes:
            self.owner_map.collider.remove(shape)
        self.owner_map = None

    def on_enter(self, owner_map):
        """Called when this actor enters a map, whether by spawning or being moved here.  By
        default, only calls ``attach_to_map``.
        """
        self.attach_to_map(owner_map)

    def on_leave(self, owner_map):
        """Called when this actor leaves a map, whether by moving elsewhere or being destroyed.  By
        default, only calls ``detach_from_map``.
        """
        self.detach_from_map(owner_map)

    def set_facing(self, facing):
        self.facing = facing

        if self.sprite:
            self.sprite.set_facing(facing)

    def update(self, dt):
        if self.sprite:
            self.sprite.update(dt)

    def to_renpy(self):
        return None

    def get_displayable(self):
        return None

    def move(self, d):
        self.pos += d
        for shape in self.shapes:
            shape.move(d)

    def move_to(self, pt):
        self.pos = pt.clone()
        for shape in self.shapes:
            shape.move_to(pt)

    def nudge(self, movement, no_slide=False, pushers=None):
        if not self.shapes:
            raise RuntimeError(f"Can't nudge actor {self!r} without a collision shape")
        elif len(self.shapes) > 1:
            raise RuntimeError(f"Can't nudge actor {self!r} with multiple collision shapes")
        if abs(movement.x) >= EPSILON:
            self.has_moved_since_last_pixel_snap = True

        is_main_nudge = pushers is False
        pushers = pushers or {}
        pushers[self] = pushers.get(self, True)

        collider = self.owner_map.collider
        shape = self.shapes[0]
        # Need to pass this to after_collisions.  Shouldn't need to clone it (as long as everyone is
        # well-behaved), since sliding returns a new vector
        previous_velocity = self.velocity

        # Set up the hit callback, which also tells other actors that we hit them
        def pass_callback(collision):
            # Moving apart is always fine
            if collision and collision.is_moving_away():
                return True

            return False
            #return self:_collision_callback(collision, pushers)

        # Main movement loop!  Try to slide in the direction of movement; if that fails, then try to
        # project our movement along a surface we hit and continue, until we hit something head-on
        # or run out of movement.
        total_movement = Vector()
        all_hits = []
        stuck_counter = 0
        world_velocity = self.velocity #XXX? + self.extrinsic_velocity
        while True:
            successful, hits = collider.sweep(shape, movement, pass_callback)
            all_hits.append(hits)
            if successful.x != 0 or successful.y != 0:
                shape.move(successful)
                total_movement += successful

            if no_slide or self.never_slide:
                break
            remaining = movement - successful
            # Skip movement that's less than a tiny fraction of a pixel.
            # This is somewhat arbitrary, but it should avoid some issues where something moves one
            # pixel every few seconds (which looks bad), and it fixes strange behavior like trying
            # to walk up a slope into a vertical wall and constantly doing tiny jumps due to sliding
            # FIXME maybe should be framerate-sensitive?  otherwise this is a bad solution to
            # walking up a wall
            if remaining.length_sq() < EPSILON:  # i.e., remaining is less than sqrt(EPSILON)
                break

            # Find the allowed slide direction that's closest to the direction of movement.
            movement, slid = Collision.slide_along_normals(hits, remaining)
            # If we're sliding, and this is our main movement, also trim our velocity
            if is_main_nudge and not self.velocity.is_zero():
                world_velocity, _ = Collision.slide_along_normals(hits, world_velocity)
            # Give up here if...
            if (
                # we were blocked...
                not slid or
                # we have barely any movement left...
                (abs(movement.x) < 1/256 and abs(movement.y) < 1/256) or
                # or our movement didn't change at all.
                # (This one happens when we're pushing an object and it doesn't
                # move, but we set no_slide on the collision.  Hmm.  FIXME?)
                movement == remaining
                ):
                break

            # Automatically break if we don't move for three iterations -- not moving once is okay
            # because we might slide, but three indicates a bad loop somewhere
            if successful.is_almost_zero():
                stuck_counter = stuck_counter + 1
                if stuck_counter >= 3:
                    if renpy.debug:
                        print(f"⚠️  BREAKING OUT OF LOOP BECAUSE WE'RE STUCK, OOPS -- {self!r} most recently tried to move {movement!r} and got {remaining!r} left")
                    break

        self.pos += total_movement

        if is_main_nudge:
            self.velocity = world_velocity #XXX? - self.extrinsic_velocity
            #XXX? self.pending_velocity += self.velocity

        # Inform the actor of everything it is /now hitting/
        # XXX
        #self.actor:each('after_collisions',
        #    total_movement, all_hits[#all_hits], pushers, is_main_nudge, previous_velocity)

        # Inform everything the actor touched that it was touched
        # XXX
        #for _, hits in ipairs(all_hits) do
        #    for _, collision in ipairs(hits) do
        #        if not collision.their_owner._pending_destruction then
        #            collision.their_owner:each('after_collision_from', self.actor, collision)

        return total_movement, all_hits


class AnonymousCollision(Actor):
    def __init__(self, shapes, **kwargs):
        super().__init__(**kwargs)
        self.shapes = shapes

    @classmethod
    def from_template(cls, template):
        self = cls(template.collision_shapes)

        if template.prop('interact passthru', False):
            self.interact_passthru = True

        return self


class ParallaxImage(Actor):
    z = -1
    def __init__(self, image, offset=None, **kwargs):
        super().__init__(**kwargs)
        self.image = image
        # XXX
        self.pos = Vector()
        self.offset = offset or Vector()

    @classmethod
    def from_layer(cls, layer):
        self = cls(layer.image, offset=layer.offset)
        self.z = layer.prop('z', -1)
        return self

    def to_renpy(self):
        # XXX
        return renpy.display.transform.Transform(self.image, alpha=0.25)

    def get_displayable(self):
        return self.image, self.offset.x, self.offset.y


class TileLayerActor(Actor):
    z = -1

    def __init__(self, map_layer, **kwargs):
        super().__init__(**kwargs)
        # XXX
        self.pos = Vector()

        self.map_layer = map_layer
        self.z = self.map_layer.prop('z', self.z)

        self.displayable = renpy.display.layout.Fixed(xfill=True, yfill=True)
        for x, y, tileset, tile_id in self.map_layer.iter_tiles():
            tx, ty = tileset.get_tile_position(tile_id)
            self.displayable.add(renpy.display.layout.Crop(
                (tx, ty, tileset.tile_width, tileset.tile_height),
                tileset.image, xpos=x, ypos=y))

        self.shapes = []
        for x, y, tileset, tile_id in self.map_layer.iter_tiles():
            tile = tileset.tiles.get(tile_id)
            if not tile:
                continue

            for shape in tile.collision_shapes:
                shape = shape.clone()
                shape.move_to(Vector(x, y))
                self.shapes.append(shape)

    def get_displayable(self):
        return self.displayable, 0, 0


class Quilt(Actor, name='zygarde quilt'):
    """An easy(ish) way to add depth to a top-down map.  Intended for maps that are drawn as one big
    single image, not tiles.

    Create a layer group with the class 'zygarde quilt' and give it an image layer and an object
    layer.  Draw rectangles around large objects (buildings, furniture, etc.), then place a point
    within each rectangle to mark its anchor (generally its bottom center).

    Each rectangle will draw as a separate object and respect depth.  Any part of the image outside
    of a rectangle won't be drawn at all.

    Note that there is no collision or interaction with the quilt's "tiles".  You can do that with
    objects on a normal object layer.
    """
    def __init__(self, image, tiles, **kwargs):
        super().__init__(**kwargs)
        self.pos = Vector()
        self.tiles = tiles

    @classmethod
    def from_template(cls, template, **kwargs):
        # XXX warn on != 1 image layers
        image = None
        rectangles = []
        points = []
        for sublayer in template.layer.sublayers:
            if sublayer.type == 'imagelayer':
                image = sublayer.image
            elif sublayer.type == 'objectgroup':
                for obj in sublayer.objects:
                    if obj.form == 'shape':
                        rectangles.append(obj.shapes[0].bbox())
                    elif obj.form == 'point':
                        points.append(Vector(obj.x, obj.y))

        tiles = []
        for x0, y0, x1, y1 in rectangles:
            # TODO warn on multiple?
            # XXX how do i handle one on a shared border??
            for point in points:
                if x0 <= point.x <= x1 and y0 <= point.y <= y1:
                    anchor = point
                    break
            else:
                anchor = Vector(x0, y0)

            tiles.append(QuiltTile(image, (x0, y0, x1, y1), anchor))

        return cls(image, tiles, **kwargs)

    def on_enter(self, *args, **kwargs):
        super().on_enter(*args, **kwargs)

        for tile in self.tiles:
            self.owner_map.add_actor(tile)


class QuiltTile(Actor):
    def __init__(self, image, bbox, anchor):
        super().__init__()

        x0, y0, x1, y1 = bbox
        # XXX as with Sprite, the anchor doesn't apply without a Fixed
        self.displayable = renpy.store.Fixed(
            renpy.store.Transform(image,
                crop=(x0, y0, x1 - x0, y1 - y0),
                xoffset=absolute(x0 - anchor.x),
                yoffset=absolute(y0 - anchor.y))
        )

        self.pos = anchor

    def get_displayable(self):
        return self.displayable, self.pos.x, self.pos.y


class Player(Actor):
    velocity = None
    pos = None
    walk_speed = 192
    decision_walk = Vector()
    interact_radius = 4
    interact_range = 48
    decision_interact = False

    def __init__(self, *, sprite_name, walk_speed=192, **kwargs):
        super().__init__(**kwargs)

        self.pos = Vector()
        self.velocity = Vector()
        self.walk_speed = walk_speed

        self.sprite_name = sprite_name
        self.sprite = self.bundle.spritesets[sprite_name].instantiate()
        #self.displayable = renpy.display.layout.Crop(self.sprite.pose.frames[0], self.sprite.spriteset.image)
        #self.displayable.xpos = 100
        #self.displayable.update()
        if self.sprite.shape:
            shape = self.sprite.shape.clone()
            shape.move_to(self.pos)
            self.shapes = [shape]

            # Automatically determine our interact range: our radius, doubled
            x0, y0, x1, y1 = shape.bbox()
            radius = ((x1 - x0) / 2 + (y1 - y0) / 2) / 2
            self.interact_range = radius * 2.0
            self.interact_radius = radius * 0.375

    def decide_walk(self, x, y):
        self.decision_walk = Vector(x, y)

    def decide_interact(self):
        self.decision_interact = True

    def update(self, dt):
        super().update(dt)

        self.velocity = self.decision_walk * self.walk_speed
        self.nudge(self.velocity * dt, pushers=False)

        is_walking = self.decision_walk.length_sq() > 0.01
        if is_walking:
            angle = (self.decision_walk.angle() / math.tau)
            f = int((angle * len(FACINGS) + 0.5) % len(FACINGS))
            self.set_facing(FACINGS[f])


        #if abs(self.decision_walk.x) > abs(self.decision_walk.y):  # or not walk.use_2d_movement then
        #    if self.decision_walk.x < 0:
        #        self.set_facing('left')
        #    elif self.decision_walk.x > 0:
        #        self.set_facing('right')
        #else:
        #    if self.decision_walk.y < 0:
        #        self.set_facing('up')
        #    elif self.decision_walk.y > 0:
        #        self.set_facing('down')

        if self.decision_interact and renpy.context_nesting_level() == 0:  # XXX blehh, unsure why necessary
            # This needs to be reset BEFORE calling on_interact, because it might throw an exception
            # that ends the interaction immediately!
            # FIXME probably this should be done at the end of the update, by the map/game
            self.decision_interact = False
            def ray_filter(collision):
                actor = collision.their_owner
                if actor is self:
                    return True

                # Allow the ray only through things that are interact_passthru.  Anything else stops
                # it, whether interactable or not
                return actor.interact_passthru
            ray = BoxShape(self.pos.x - self.interact_radius, self.pos.y - self.interact_radius, self.interact_radius * 2, self.interact_radius * 2)
            if is_walking:
                ray_direction = self.decision_walk.normalized()
            else:
                ray_direction = FACING_TO_VECTOR[self.facing]
            successful, hits = self.owner_map.collider.sweep(ray, ray_direction * self.interact_range, ray_filter)
            for hit in hits:
                target = hit.their_owner
                if target is not self and hasattr(type(target), 'on_interact'):
                    target.on_interact(self)
                    break

        self.decision_walk = Vector()

        self.update_pose()

    def update_pose(self):
        if not self.sprite:
            return

        self.sprite.set_pose(self.determine_pose())

    def determine_pose(self):
        if not self.velocity.is_zero():
            return 'walk'

        return 'stand'

    def to_renpy(self):
        return self.sprite.get_displayable()

    def get_displayable(self):
        return self.sprite.get_displayable(), int(self.pos.x + 0.5), int(self.pos.y + 0.5)


class CherryKissesDecoration(Actor):
    def __init__(self, *, quip, portrait, full_sprite_name, x, y, anchor, **kwargs):
        super().__init__(**kwargs)

        self.quip = quip
        self.portrait = portrait

        self.pos = Vector(x, y)
        #self.displayable = renpy.display.layout.Crop((*tileset.get_tile_position(tile_id), tileset.tile_width, tileset.tile_height), tileset.image)

        sprite_name, _, pose_name = full_sprite_name.partition('/')
        self.sprite = self.bundle.spritesets[sprite_name].instantiate(pose_name)
        if self.sprite.shape:
            shape = self.sprite.shape.clone()
            shape.move_to(self.pos)
            self.shapes = [shape]

    def on_interact(self, player):
        renpy.call_in_new_context('zygarde_call', self.owner_map, 'show_generic_quip', self.quip, self.portrait, _clear_layers=False)

    def get_displayable(self):
        return self.sprite.get_displayable(), self.pos.x, self.pos.y


class Jump(Actor, name='zygarde jump'):
    def __init__(self, *, pos, sprite, shapes, facing='down', label, **kwargs):
        super().__init__(**kwargs)

        self.pos = pos
        self.label = label

        self.sprite = sprite
        self.set_facing(facing)
        if shapes:
            self.shapes = [shape.clone() for shape in shapes]
            # FIXME augh, this is relative from a sprite but absolute from a one-off shape.
            # probably something that should be fixed in object parsing?
            #self.shape.move_to(self.pos)

    @classmethod
    def from_template(cls, template, bundle=None, **kwargs):
        sprite = None
        shapes = []

        full_sprite_name = template.prop('sprite name')
        if full_sprite_name and bundle:
            sprite_name, _, pose = full_sprite_name.partition('/')
            sprite = bundle.spritesets[sprite_name].instantiate(pose)
            if sprite.shape:
                shape = sprite.shape.clone()
                shape.move_to(template.position)
                shapes = [shape]

        if not shapes and template.collision_shapes:
            shapes = template.collision_shapes

        self = cls(
            pos=template.position,
            sprite=sprite,
            shapes=shapes,
            facing=template.prop('facing', 'down'),
            label=template.prop('label'),
            bundle=bundle,
            **kwargs,
        )

        # TODO these is common enough, i wonder if they should work on arbitrary actors?
        self.z = template.prop('z', self.z)
        self.altitude = template.prop('altitude', self.altitude)

        return self

    def on_interact(self, player):
        # XXX ok but how do i do a jump that advances the game?
        # XXX how do i return from a screen??  i don't actually...  understand how that happens,
        # even via Return()
        renpy.checkpoint()  # XXX this doesn't seem to work; rollback doesn't stop here?
        #renpy.call_in_new_context('zygarde_call', self.owner_map, self.label)
        # XXX using normal 'call' causes us to drop out of the screen loop...  oh probably because
        # of _return is nothing...
        #renpy.call('zygarde_call', self.owner_map, self.label)
        # XXX there's a brief black flicker after returning from this, oy
        #
        #renpy.store._return = self.label
        renpy.end_interaction(self.label)

    def get_displayable(self):
        if self.sprite:
            return self.sprite.get_displayable(), self.pos.x, self.pos.y
        else:
            return None


class Game:
    renderer = None
    actors = ()
    camera = Vector()
    blockmap_size = 128

    debug_draw_shapes = True

    freeze = False

    def __init__(self, *,
                initial_map=None, root=None, bundle=None,
                player=None, player_sprite_name=None, player_speed=192,
            ):
        if bundle is not None:
            self.bundle = bundle
        elif player is not None:
            self.bundle = player.bundle
        elif root is not None:
            self.bundle = TiledBundle(root)

        if player is not None:
            self.player = player
        else:
            self.player = Player(sprite_name=player_sprite_name, walk_speed=player_speed, bundle=self.bundle)

        self.collider = Collider(self.blockmap_size)
        if initial_map:
            self.change_map(initial_map)

    # Pickle: Don't pickle the collider.  Recreate it entirely on load.
    # XXX this won't work if there are any shapes in the collider that aren't an actor's .shapes
    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop('collider', None)
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)

        self.collider = Collider(self.blockmap_size)
        for actor in self.actors:
            actor.attach_to_map(self)

    # Rollback: Don't rollback the collider, either; it's full of weak types that don't pickle well.
    # Instead, actors update their position after rollback.
    nosave = {
        'collider',
    }

    def _clean(self):
        return self.__getstate__()

    def _rollback(self, compressed):
        self.__dict__.clear()
        self.__setstate__(compressed)

    # TODO these should probably check for being on the right map etc
    def add_actor(self, actor, *, key=None):
        self.actors.append(actor)
        if key is not None:
            actor._key = key
            self.actors_by_key[key] = actor
        actor.on_enter(self)

    def remove_actor(self, actor):
        actor.on_leave(self)
        if actor._key:
            self.actors_by_key.pop(actor._key)
            actor._key = None
        self.actors.remove(actor)

    def remove_actor_by_key(self, key):
        actor = self.actors_by_key.get(key)
        if actor:
            self.remove_actor(actor)
            return actor
        else:
            return None

    def change_map(self, new_map):
        if isinstance(new_map, str):
            new_map = self.bundle.load(new_map)

        self.actors = []
        self.actors_by_key = {}
        self.current_map = new_map
        self.player.move_to(new_map.player_start)
        self.add_actor(self.player)

        map_margin = 32
        self.add_actor(AnonymousCollision([
            BoxShape(0, -map_margin, new_map.width, map_margin),  # top
            BoxShape(0, new_map.height, new_map.width, map_margin),  # bottom
            BoxShape(-map_margin, 0, map_margin, new_map.height),  # left
            BoxShape(new_map.width, 0, map_margin, new_map.height),  # left
        ]))

        # Extract actors from the map
        for layer in new_map.layers:
            if layer.type == 'imagelayer':
                self.add_actor(ParallaxImage.from_layer(layer))
            elif layer.type == 'tilelayer':
                self.add_actor(TileLayerActor(layer))
        for template in new_map.actor_templates:
            if template.kind == 'generic decor':
                # XXX from cherry kisses
                self.add_actor(CherryKissesDecoration(
                    full_sprite_name=template.prop('sprite name'),
                    x=template.position.x,
                    y=template.position.y,
                    anchor=template.tile.anchor,
                    quip=template.prop('quip'),
                    portrait=template.prop('quip pose', 'default').replace(' ', '_'),
                    bundle=self.bundle,
                ))
            elif template.kind == 'collision' or template.kind is None:
                self.add_actor(AnonymousCollision(template.collision_shapes))
            elif template.kind in Actor.NAMED_ACTOR_TYPES:
                cls = Actor.NAMED_ACTOR_TYPES[template.kind]
                self.add_actor(cls.from_template(template, bundle=self.bundle), key=template.key)
            else:
                warnings.warn(
                    f"Found an object with an unrecognized actor type {template.kind!r} in {new_map.path}, layer {template.layer.name!r}, at {template.position}")

    def update(self, dt):
        if self.freeze:
            return

        for actor in self.actors:
            actor.update(dt)

    def run(self):
        """Allow the game to take control, until it's exited again with a 'zygarde jump' interaction
        or similar.  (Custom actors can call `renpy.end_interaction` with either the name of a label
        to jump to, or `None` to simply resume from where this function was called.)

        This function usually performs a jump, but it isn't required to, so you may want to put a
        sensible fallback jump after this call (or put it inside a loop, etc).
        """
        label = renpy.call_screen('zygarde_run', self)
        if label is not None:
            renpy.jump(label)

    # Rendering
    # XXX rather renpy-specific, but, whatever?

    def set_renderer(self, renderer):
        self.renderer = renderer

        self.renderer.style.xsize = self.current_map.width
        self.renderer.style.ysize = self.current_map.height

        self.actor_to_displayable = {}
        self.displayable_to_actor = {}
        for actor in self.actors:
            disp = actor.to_renpy()
            if not disp:
                continue
            self.actor_to_displayable[actor] = disp
            self.displayable_to_actor[disp] = actor
            #self.renderer.add(disp)

    def update_camera(self, width, height):
        mx = width * 0.375
        my = height * 0.375
        if self.current_map.width < width:
            # Too-small map just gets centered
            camera_x = (self.current_map.width - width) / 2
        else:
            # Fit player within the margins
            camera_x = max(self.player.pos.x + mx - width,  min(self.player.pos.x - mx, self.camera.x))
            # Cap to map edges, or center if the map is smaller than the viewport
            camera_x = max(0, min(self.current_map.width - width, camera_x))

        if self.current_map.height < height:
            camera_y = (self.current_map.height - height) / 2
        else:
            camera_y = max(self.player.pos.y + my - height, min(self.player.pos.y - my, self.camera.y))
            camera_y = max(0, min(self.current_map.height - height, camera_y))

        self.camera = Vector(camera_x, camera_y)

    def get_displayables(self):
        tups = []
        for actor in sorted(self.actors, key=lambda actor: actor.z):
            ret = actor.get_displayable()
            if ret is not None:
                tups.append((actor, *ret))
        tups.sort(key=lambda tup: (tup[0].z, tup[0].pos.y + tup[0].altitude))
        for actor, d, x, y in tups:
            if actor.transform:
                d = actor.transform(d)
            yield d, x, y

        # FIXME this is mad slow and i think it's bc it breaks caching by creating new things every frame?
        if self.debug_draw_shapes:
            for shape, owner in self.collider.shapes.items():
                if isinstance(shape, BoxShape):
                    yield renpy.store.Fixed(renpy.store.Solid('#f006'), xsize=absolute(shape.width), ysize=absolute(shape.height)), shape.x0, shape.y0
                elif isinstance(shape, PolygonShape):
                    yield PolygonDisplayable(shape.points, color='#f00'), shape.x0, shape.y0
            for actor in self.actors:
                if hasattr(actor, 'pos'):
                    yield renpy.store.Solid('#f00', xsize=2, ysize=2), actor.pos.x - 1, actor.pos.y - 1
