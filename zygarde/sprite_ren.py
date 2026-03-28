"""Tiled JSON map parser."""

"""renpy
init -100 python in zygarde:
"""


# In clockwise order, starting from right, which matches the sweep atan2 makes
FACING_TO_VECTOR = dict(
    right=Vector(1, 0),
    down_right=Vector(1, 1).normalized(),
    down=Vector(0, 1),
    down_left=Vector(-1, 1).normalized(),
    left=Vector(-1, 0),
    up_left=Vector(-1, -1).normalized(),
    up=Vector(0, -1),
    up_right=Vector(1, -1).normalized(),
)
FACINGS = list(FACING_TO_VECTOR)


class SpriteSet:
    """Contains a number of 'poses', each of which is an animation.  Can switch between them and animate them."""

    default_pose = None

    def __init__(self, name, image):
        self.name = name
        self.poses = {}  # name => facing => FacedPose
        self.default_pose = None
        self.default_shape = None
        self.image = image

    def add_pose(
            self, *,
            name, anchor, frames, durations, shape=None, loopto=0, facing='right', mirrored=False, symmetrical=False,
        ):
        """Adds a new pose, which may be animated.  All frames are presumed to
        be the same size, and all frames of all poses must be part of the same
        image.  Adding a new pose with the same name is an error, EXCEPT in the
        case of adding a left view to a pose that only has a right view defined
        (or vice versa).
        Arguments:
          name: The name of the pose, used with Sprite:set_pose.
          anchor: When Sprite:draw_at is called, the sprite will be positioned such
             that this point (a Vector) on the sprite appears at the desired
             position.
          shape: An optional collision shape.  Somewhat clumsy at the moment.
        FIXME i think the 'inheritance' behavior for side-view is totally accidental since it don't work for top-down.  maybe copy shape + anchor from default pose if it doesn't yet exist?  but urgh wait, i want to avoid changing collision shape as much as humanly possible, so i really do only want one of them, but it only gets copied around because (a) i generate both left+right right from the beginning and (b) changing pose doesn't change shape by default.  i should do something about all this, sometime.
          frames: A list of Quads defining how to cut out each frame.
          durations: Frame durations, in seconds.  Passed directly to anim8.
          loopto: Frame to loop to after reaching the end of the animation, or None if it should stop.
          mirrored: If true, the frames face to the left, and will be mirrored when
             the sprite faces right (rather than the other way around).
          symmetrical: If true, the pose is taken to be explicitly symmetrical, meaning it will be used
             as-is for both left and right facings (with no flipping).  Useful for, e.g., a pose in a
             sidescroller that faces directly towards or away from the camera (which may not actually be
             symmetrical).
        FIXME that behavior exists for a reason but also is kind of absurd
        FIXME it is now possible to have only SOME facings for a particular sprite, oof
        """

        if name in self.poses:
            pose_facings = self.poses[name]
            if facing in pose_facings and pose_facings[facing].explicit:
                raise RuntimeError(f"Pose {name!r} (facing {facing}) already exists for sprite {self.name!r}")
        else:
            pose_facings = self.poses[name] = {}

        if self.default_shape is None and shape is not None:
            self.default_shape = shape
        if self.default_shape is not None and shape is None:
            shape = self.default_shape

        # FIXME this is pretty hokey and seems really specific to platformers
        normal_data = FacedPose(
            name=name,
            facing=facing,
            frames=frames,
            durations=durations,
            shape=shape,
            anchor=anchor,
            mirrored=mirrored,
            #source_tile = source_tile,
        )

        if facing == 'up' or facing == 'down':
            pose_facings[facing] = normal_data
        else:  # left or right
            # FIXME doesn't actually handle diagonal sprites correctly
            # FIXME this assumes the frames are all the same size; either avoid
            # requiring that (which may be impossible) or explicitly enforce it
            if symmetrical:
                left_data, right_data = normal_data, normal_data
            else:
                if shape:
                    mirrored_shape = shape.flipx(0)
                else:
                    mirrored_shape = None
                sprite_width = frames[0][2]
                mirrored_data = FacedPose(
                    name=name,
                    facing='right' if facing == 'left' else 'left',
                    frames=frames,
                    durations=durations,
                    shape=mirrored_shape,
                    anchor=Vector(sprite_width - anchor.x, anchor.y),
                    mirrored=not mirrored,
                    explicit=False,
                    #source_tile = source_tile,
                )

                # Handle asymmetry
                if facing == 'left':
                    left_data, right_data = normal_data, mirrored_data
                else:
                    left_data, right_data = mirrored_data, normal_data

            # Assign the pose facings
            if 'left' not in pose_facings or not pose_facings['left'].explicit:
                pose_facings['left'] = left_data
            if 'right' not in pose_facings or not pose_facings['right'].explicit:
                pose_facings['right'] = right_data

        if not self.default_pose:
            self.default_pose = name

    # A Sprite is a definition; call this to get an instance with state, which can
    # draw itself and remember its current pose
    def instantiate(self, *args, **kwargs):
        return Sprite(self, *args, **kwargs)


class Sprite:
    pose = None
    changed_this_frame = False
    anim = None
    loop_callback = None

    def __init__(self, spriteset, pose_name=None, facing='right'):
        self.spriteset = spriteset
        self.scale = 1
        self.speed = 1
        self.facing = facing

        if pose_name and pose_name not in spriteset.poses:
            self._gripe_no_such_pose(pose_name)
        self._set_pose(pose_name or spriteset.default_pose)

    # Change to the given pose.
    # If given, the callback will be called the next time the animation reaches its end, /or/ the next
    # time the pose is changed.  It will be passed an argument that's true if the pose was changed.
    def set_pose(self, pose_name, callback=None):
        if pose_name == self.pose.name:
            # "Changing" to the same pose shouldn't restart it
            if callback:
                if self.anim.status == 'paused' and self.anim.timer == self.anim.totalDuration:
                    # Special case: if we're already at this pose, and it's stopped at the end, run the
                    # new callback now; otherwise it will likely never run!
                    callback()
                else:
                    self._add_loop_callback(callback)
        elif pose_name in self.spriteset.poses:
            self._set_pose(pose_name)
            if callback:
                self._add_loop_callback(callback)
        else:
            self._gripe_no_such_pose(pose_name)

    def _gripe_no_such_pose(self, pose_name):
        all_poses = ", ".join(sorted(self.spriteset.poses.keys()))
        raise ValueError(f"No such pose {pose_name!r} for {self.spriteset.name!r} (available: {all_poses})")

    # Internal method that actually changes the pose.
    # Doesn't check whether the pose exists, and changing to the current pose will restart it.
    def _set_pose(self, pose_name):
        # If we still have a pending callback, run it now
        self.run_loop_callback(True)

        # Pick the closest available facing
        poseset = self.spriteset.poses[pose_name]
        if self.facing in poseset:
            self.actual_facing = self.facing
        else:
            nf = len(FACINGS)
            f = FACINGS.index(self.facing)
            current = FACINGS.index(self.actual_facing)
            current_opposite = (current + nf // 2) % nf
            for df in range(1, nf // 2 + 1):
                f1 = (f - df) % nf
                f2 = (f + df) % nf
                if f2 == current or (f2 == current_opposite and f1 != current):
                    f1, f2 = f2, f1
                if FACINGS[f1] in poseset:
                    self.actual_facing = FACINGS[f1]
                    break
                elif FACINGS[f2] in poseset:
                    self.actual_facing = FACINGS[f2]
                    break
            else:
                self.actual_facing = self.facing

        self.pose = poseset[self.actual_facing]
        self.pose_name = pose_name

        # TODO we could avoid cloning so much if we just kept the timer on ourselves?
        #self.anim = data.animation:clone()
        #self.anim.onLoop = function(anim, loops)
        #    self:run_loop_callback(false)
        #    local f = data.animation.onLoop
        #    if type(f) == 'function' then
        #        f(anim, loops)
        #    elseif f then
        #        anim[f](anim, loops)
        #    end
        #end
        self.anchor = self.pose.anchor
        self.shape = self.pose.shape

        self.anim_timer = 0
        self.anim_frame = 0

        # If update() sees this flag is set, it clears the flag and skips the
        # update, so that changing the pose and then updating won't skip part of
        # the new pose's first frame.  All of the draw methods clear this flag, so
        # changing the pose after updating won't skip the next frame's update.
        self.changed_this_frame = True

    # Set a function to be called whenever the current pose reaches its end.
    # If the pose is changed before that happens, the callback is abandoned.
    # TODO this could probably be neater?
    def _add_loop_callback(self, callback):
        if self.loop_callback:
            old = self.loop_callback
            def new(interrupted):
                callback(interrupted)
                old(interrupted)
            self.loop_callback = new
        else:
            self.loop_callback = callback

    def run_loop_callback(self, interrupted):
        if self.loop_callback:
            # Delete it FIRST, since it could try to set the pose itself, which would then recurse!
            # TODO what on earth should happen in that case?  should the callback win and we abort the current set_pose?
            cb = self.loop_callback
            self.loop_callback = None
            cb(interrupted)

    def set_facing(self, facing):
        if facing != self.facing:
            self.facing = facing
            # Restart the animation if we're changing direction
            self._set_pose(self.pose_name)

    def set_scale(self, scale):
        self.scale = scale

    def set_speed(self, speed):
        self.speed = speed

    """
    def getDimensions()
        local w, h = self.anim:getDimensions()
        return w * self.scale, h * self.scale
    """

    def update(self, dt):
        if self.changed_this_frame:
            self.changed_this_frame = False
            return

        self.anim_timer += dt * self.speed
        while self.anim_timer > self.pose.durations[self.anim_frame]:
            self.anim_timer -= self.pose.durations[self.anim_frame]
            self.anim_frame = (self.anim_frame + 1) % len(self.pose.durations)

    def get_displayable(self):
        # TODO feels probably more efficient to use an ATL wrapper here?
        cropspec = self.pose.frames[self.anim_frame]
        if self.pose.mirrored:
            _, _, w, _ = cropspec
            d = renpy.store.Transform(
                self.spriteset.image,
                crop=cropspec,
                xoffset=absolute(-(w - self.pose.anchor.x)),
                yoffset=absolute(-self.pose.anchor.y),
                xzoom=-1,
            )
        else:
            d = renpy.store.Transform(
                self.spriteset.image,
                crop=cropspec,
                xoffset=absolute(-self.pose.anchor.x),
                yoffset=absolute(-self.pose.anchor.y))
        # XXX not sure why this Fixed wrapper is necessary, but the anchor doesn't apply otherwise?
        return renpy.store.Fixed(d)
        #return renpy.store.Fixed(d, renpy.store.Solid('#f00', xsize=4, ysize=4))

"""
    def draw_at(x, y)
        if Vector.isvector(x) then
            x, y = x:unpack()
        end
        self.changed_this_frame = false
        # TODO hm, how do i auto-batch?  shame there's nothing for doing that
        # built in?  seems an obvious thing
        self.anim:draw(
            self.spriteset.image,
            math.floor(x - self.anchor.x * self.scale + 0.5),
            math.floor(y - self.anchor.y * self.scale + 0.5),
            0, self.scale, self.scale)

    def draw_anchorless(x, y)
        if Vector.isvector(x) then
            x, y = x:unpack()
        end
        self.changed_this_frame = false
        self.anim:draw(
            self.spriteset.image,
            math.floor(x + 0.5),
            math.floor(y + 0.5),
            0, self.scale, self.scale)

    def draw_transformed(x, y, r, sx, sy)
        self.changed_this_frame = false
        sy = (sy or sx or 1) * self.scale
        sx = (sx or 1) * self.scale
        local rx = math.floor(x - self.anchor.x * sx + 0.5)
        local ry = math.floor(y - self.anchor.y * sy + 0.5)
        love.graphics.push()
        love.graphics.translate(x, y)
        love.graphics.rotate(r)
        self.anim:draw(self.spriteset.image, rx - x, ry - y, 0, sx, sy)
        love.graphics.pop()
"""


class FacedPose:
    def __init__(self, name, facing, *, frames, durations, shape, anchor, mirrored=False, explicit=True):
        self.name = name
        self.facing = facing
        self.frames = frames
        self.durations = durations
        self.shape = shape
        self.anchor = anchor
        self.mirrored = mirrored
        self.explicit = explicit
