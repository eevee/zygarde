"""Tiled JSON map parser."""

"""renpy
init -100 python in zygarde:
"""

import math
import weakref

EPSILON = 1e-6

Shape = None


def zero_trim(n):
    if abs(n) < EPSILON:
        return 0.
    else:
        return n


class Collision:
    # (Vector) How far this shape attempted to move
    attempted: Vector = None
    # (bool) Whether the shapes already overlapped, before any movement
    #overlapped: bool = False
    # (Shape) The shapes themselves
    our_shape: Shape = None
    their_shape: Shape = None

    # (number) How much of 'attempted' this shape *could* move before coming
    # into contact with the other shape, as a fraction
    # NOTE: If 'attempted' is a zero vector, this is meaningless.
    # NOTE: This may be negative, if the shapes were already touching or
    # overlapping!
    contact_start: float = 0.
    # (number) How much of 'attempted' this shape would need to move before
    # passing out its other side, as a fraction >= 0
    # NOTE: If 'attempted' is a zero vector, this is meaningless.
    contact_end: float = 0.
    # (number) The type of contact resulting from the attempted movement:
    # negative if moving apart, zero if sliding exactly against one another,
    # positive if collision
    # NOTE: Negative can only occur for overlapping shapes; separate shapes
    # moving apart don't produce a Collision at all.
    contact_type: int = 0

    # Collisions have two normals in order to handle corner-corner collisions:
    # one on the left and one on the right.  For head-on collisions, both will
    # exist and be the same; for corner collisions, both will exist and be
    # different; for any other collision, only one will exist.
    # Note that at least one will always exist EXCEPT when contact_type < 0,
    # i.e. when the shapes overlap and are moving apart.
    # XXX should this be normalized?  Probably
    # (Vector?) The normal vector of the closest surface on our left side,
    # when looking along the direction of movement.  If the other shape is
    # solid, this is what stops us from moving more leftward
    left_normal: Vector = None
    # (Vector?) Same, but for the right side
    right_normal: Vector = None
    # TODO get rid of these later?
    left_normal_dot: float = None
    right_normal_dot: float = None

    # TODO still unsure about these, used mainly for contact detection
    our_point: Vector = None
    their_point: Vector = None
    axis: Vector = None

    # Properties added to collisions that come out of Collider:sweep().  These
    # WILL NOT EXIST for other collisions!
    # (bool/string) Whether the collision allows us to continue moving.  May
    # also be one of two special strings; see sweep() documentation
    passable = False
    # (?) The registered owners of the respective shapes
    # Note that these are added very early by Collider:sweep(), so unlike the
    # other properties here, these are available in a pass_callback
    our_owner = None
    their_owner = None
    # (Vector) How far this shape ultimately moved
    successful = None
    # (number) How far this shape moved, as a fraction of 'attempted'
    success_fraction = None
    # (number) The type of contact left after the movement: -1 if overlapping,
    # 0 if touching, 1 if no contact
    success_state = None

    # XXX
    no_slide = False

    def __init__(self, our_shape, their_shape, movement):
        self.our_shape = our_shape
        self.their_shape = their_shape
        self.attempted = movement

        self.contact_start = -math.inf  #max_inner_fraction,
        self.contact_end = math.inf  #min_outer_fraction,
        self.contact_type = -1
        self.distance = -math.inf  #max_real_distance,

        self.left_normal = None  #left_normal,
        self.right_normal = None  #right_normal,
        self.left_normal_dot = -math.inf  #max_left_normal_dot,
        self.right_normal_dot = -math.inf  #max_right_normal_dot,

        # If this shape is trying to slide exactly parallel to the other, this will be the contact
        # normal of that slide.
        # TODO i kind of want to remove this somehow.  feels like such a weird ass special case i don't
        # know.  also what happens if they're initially touching at corners?
        self._have_slide_axis = False

    # -------------------------------------------------------------------------------------------------
    # Basic query API

    @property
    def overlapped(self):
        return self.distance < 0

    @property
    def arbitrary_normal(self):
        # This comes up rather a lot
        return self.left_normal or self.right_normal

    def is_moving_away(self):
        return self.contact_type < 0

    # Are we specifically stopped by this collision?
    def is_blocked(self):
        return self.passable is False

    # Is this obstacle solid, regardles of whether we're actually hitting it?
    def is_solid(self):
        return self.passable is not True

    _CONTACT_TYPE_LABELS = {
        -1: 'overlap',
        0: 'touch',
        1: 'collide',
    }
    def print(self):
        print(f"COLLISION: attempted {self.attempted!r}")
        print(f"       us: {self.our_shape!r} via {self.our_owner!r}")
        print(f"     them: {self.their_shape!r} via {self.their_owner!r}")
        print(f"  normals: left {repr(self.left_normal):<20s} // right {repr(self.right_normal):<20s}")
        print(f"  contact: {self._CONTACT_TYPE_LABELS[self.contact_type]} ({self.contact_type}), {'overlapped' if self.overlapped else 'separated'} by {self.distance:.2f} // {self.contact_start:.2f} to {self.contact_end:.2f}")
        if self.passable is not None:
            print(f"  results: passable? {self.passable} // successful {self.success_fraction:.2f} {self.successful} {self._CONTACT_TYPE_LABELS[self.success_state]} ({self.success_state})")

    # Return whether either of our normals faces < 90° of the given direction
    # (i.e., is within the half-plane described by the given normal).  Perfect
    # right angles return false!
    # For example, a typical one-way platform blocks if the collision faces up.
    def faces(self, direction):
        if self.left_normal and self.left_normal * direction >= EPSILON:
            return True
        if self.right_normal and self.right_normal * direction >= EPSILON:
            return True
        return False

    # Return whether this collision's final state touches only at a single corner.
    def is_corner_touch(self):
        if self.success_state is None:
            # Don't know
            return None

        if self.passable is not False and self.success_state == 0 and \
                abs(self.success_fraction - self.contact_start) < EPSILON:
            # If we're sliding or otherwise not blocked, and our success fraction is
            # equal to contact_start, then we were blocked from actually moving it
            # by something else
            # XXX not sure whether this works correctly for non-axis-aligned-rectangles, but those don't
            # exactly come up a lot
            return True
        elif not self.passable and self.left_normal and self.right_normal and abs(self.left_normal * self.right_normal) < EPSILON:
            # We hit it head-on in two different directions and were blocked in both, which is a
            # classic corner collision
            return True
        else:
            return False

    """
# NOTE: this is very rough, doesn't work for overlaps, may or may not work for
# concave shapes, and assumes the movement has already happened and the
# objects are now touching!  blorf
function Collision:get_contact()
    if self.overlapped then
        # Someday...
        return
    end
    # FIXME this kinda flickers when standing next to a corner?

    # FIXME find this out thanks
    #print("is axis redundant?", self.axis, self.left_normal, self.right_normal)

    # This is counter-clockwise from the normal, so it'll order contacts
    # clockwise around us
    local contact = -self.axis:perpendicular()
    # find_edge returns clockwise points, but two shapes against each other
    # have different winding orders for the same edge (like gears), so swap
    # their points to make them both ccw relative to us
    local our_first, our_second = self.our_shape:find_edge(self.our_point, self.axis)
    local their_second, their_first = self.their_shape:find_edge(self.their_point, self.axis)

    local our_first_dot = our_first * contact
    local our_second_dot = our_second * contact
    local their_first_dot = their_first * contact
    local their_second_dot = their_second * contact
    # These are already ordered from left to right (when looking along the
    # normal, i.e. counter-clockwise around us), so there are only four cases:
    # No overlap
    if our_second_dot < their_first_dot or their_second_dot < our_first_dot then
        # No overlap
        return
    else
        local first, second
        if our_first_dot < their_first_dot then
            first = their_first
        else
            first = our_first
        end
        if our_second_dot < their_second_dot then
            second = our_second
        else
            second = their_second
        end
        if game then
            table.insert(game.debug_draws, function()
                love.graphics.setColor(1, 0.25, 1)
                if (first - second):len2() > 1 then
                    love.graphics.line(first.x, first.y, second:unpack())
                else
                    love.graphics.circle('fill', first.x, first.y, 2)
                end
            end)
        end
        return first, second
    end
end
    """

    @classmethod
    def slide_along_normals(cls, collisions, direction):
        """Given a set of collisions, slide a movement (or velocity?) vector along them using their
        normals, and return the slid vector and a bool indicating whether any sliding was necessary.
        This works best if the direction of the given vector is "kinda-sorta close to" to direction
        of movement that produced the collisions; if it's in completely the opposite direction, none
        of the normals will even face it, and nothing will happen.
        """
        # TODO i observe that most of this has nothing to do with 'direction' and is just about
        # computing axes from a set of collisions.  should a set of collisions be a first-class
        # thing?
        axis, _, _ = cls.get_slide_axis(collisions, direction)
        if axis:
            if axis @ direction == 0:
                # Totally blocked, no slide
                return Vector(), False
            else:
                return direction - direction.project_on(axis), True
        else:
            return direction, True

    @classmethod
    def get_slide_axis(cls, collisions, direction):
        """Given a set of collisions and a direction of movement (or velocity), find the axis that
        allows the most freedom of movement.
        Returns
          axis, left_collision, right_collision
        where 'axis' is either the most oppressive normal or nil if nothing is blocking movement,
        and the two collisions are the ones slid along.
        """
        min_left_dot = 0
        min_left_collision = None
        min_right_dot = 0
        min_right_collision = None
        blocked_left = False
        blocked_right = False

        # Each collision tracks two normals: the nearest surface blocking movement on the left, and
        # the nearest on the right (relative to the direction of movement).  Most collisions only
        # have one or the other, meaning we hit a wall on that side.  If a single collision has BOTH
        # normals, that means this is a corner-corner collision, which is ambiguous: we could slide
        # either way, and we'll pick whichever is closest to our direction of movement.
        # If there are two DIFFERENT collisions, one with only a left normal and one with only a
        # right normal, then we're stuck: we're completely blocked by separate objects on both
        # sides, like being wedged into the corner of a room.
        # However, if there's a collision with ONLY (e.g.) a left normal and another collision with
        # BOTH normals, we're fine: the corner-corner collision allows us to move either direction,
        # so we'll use whichever left normal is most oppressive.
        # Of course, if there are a zillion collisions that all have only left normals, that's also
        # fine, and we'll slide along the most oppressive of those, too.
        # FIXME wait, are these dot products even correct for an arbitrary vector like this?  should
        # i be taking new ones?
        # FIXME the "two different collisions" case is wrong; if you run smack into something,
        # you'll get the same normal on both sides.  the trouble is that this is used to slide
        # velocity, which is not necessarily pointing in the same direction as the movement was to
        # get these normals.  this SHOULD still be enough information, i just need to use it a bit
        # better

        for collision in collisions:
            # FIXME probably only consider "slide" when the given vector is not in fact perpendicular?
            # FIXME hey hey also, should we be using success_state here?
            if (not collision.passable or collision.passable == 'slide') and not collision.no_slide:
                #print('))) slide', collision, collision.touchtype, collision.blocks, collision.shape, collision.left_normal, collision.right_normal)
                # TODO comment stuff in shapes.lua
                # TODO explain why i used <= below (oh no i don't remember, but i think it was related to how this is done against the last slide only)
                # FIXME i'm now using normals compared against our /last slide/ on our /velocity/ and it's unclear what ramifications that could have (especially since it already had enough ramifications to need the <=) # think about this i guess lol

                if collision.left_normal:
                    if collision.left_normal_dot <= min_left_dot:
                        min_left_dot = collision.left_normal_dot
                        min_left_collision = collision
                    # If we have a left normal but NOT a right normal, then we're blocked on the
                    # left side
                    if not collision.right_normal:
                        blocked_left = True
                if collision.right_normal:
                    if collision.right_normal_dot <= min_right_dot:
                        min_right_dot = collision.right_normal_dot
                        min_right_collision = collision
                    if not collision.left_normal:
                        blocked_right = True

        # If we're blocked on both sides, we can't possibly move at all
        if blocked_left and blocked_right:
            # ...UNLESS we're blocked by walls parallel to us (i.e. dot of 0), in
            # which case we can perfectly slide between them!
            if min_left_dot == 0 and min_right_dot == 0:
                return None, min_left_collision, min_right_collision
            return -direction, min_left_collision, min_right_collision

        # Otherwise, we can probably slide
        if min_left_collision and min_right_collision:
            # We hit a corner somewhere!  If we also hit a wall, then we have to
            # slide in that direction.  Otherwise, we pick the normal with the
            # BIGGEST dot, which is furthest away from the direction and thus the
            # least disruptive.  In the case of a tie, this was a perfect corner
            # collision, so we give up and stop.
            if blocked_left:
                axis = min_left_collision.left_normal
            elif blocked_right:
                axis = min_right_collision.right_normal
            elif min_right_dot > min_left_dot:
                axis = min_right_collision.right_normal
            elif min_left_dot > min_right_dot:
                axis = min_left_collision.left_normal
            else:
                # They're equal, so we ran smack into a corner.  This will
                # probably slide the /movement/ to zero, but velocity may be
                # moving in a different direction
                # XXX why does this look different from the other corner cases...?
                axis = min_left_collision.left_normal
                #return Vector(), false
        elif min_left_collision:
            axis = min_left_collision.left_normal
        elif min_right_collision:
            axis = min_right_collision.right_normal
        else:
            axis = None

        return axis, min_left_collision, min_right_collision

    """
# There's no init(); this blesses an existing collision table
function Collision.bless(class, collision)
    # Populate a few deprecated properties
    # TODO remove these sometime
    collision.touchdist = collision.contact_start
    collision.shape = collision.their_shape
    if collision.overlapped then
        collision.touchtype = -1
    else
        collision.touchtype = collision.contact_type
    end

    # This comes up rather a lot
    collision.arbitrary_normal = collision.left_normal or collision.right_normal

    return setmetatable(collision, class)
end
"""

    # -------------------------------------------------------------------------------------------------
    # Collision detection

    # Check us for a collision along a single axis.
    # See Shape.sweep_towards() for the higher-level overview.
    def sweep_along_axis(self, fullaxis):
        # Much of this work is done with the original unscaled normal for precision purposes (and
        # for getting nice numbers in debug output), but we do need a unit vector sometimes
        axis_length = fullaxis.length()

        # Project both shapes onto the axis.  This returns the ends of the resulting span (which
        # are scalar numbers, in the axis's own units), and two points on the shapes corresponding
        # to those ends.
        # The rest of this loop is essentially working with a number line:
        #      ....AAAAAAA..........BBBBB.....  (-> positive direction)
        #      min1↑     ↑max1  min2↑   ↑max2
        # Distance between the nearest and farthest points, in axis units (positive for separated,
        # negative for overlapping):
        min1, max1 = self.our_shape.project_onto_axis(fullaxis)
        min2, max2 = self.their_shape.project_onto_axis(fullaxis)
        # The axis might point either from us to them or from them to us, but we want it pointing
        # towards us (even if it's our axis!), to make it a collision normal.  That means B should
        # come FIRST, with our side facing them further left, so the above example needs flipping:
        #      ....BBBBB..........AAAAAAA.....
        #      max2↑   ↑min2  max1↑     ↑min1
        # Easy enough.  But what if A and B overlap, perhaps completely?
        #      ....BBBBBBBBBBB&&&&&&&&&&&&&BBB.....
        #      min2↑          ↑min1   max1↑  ↑max2
        # For overlaps, this shape is moving "towards" the other if it would make the penetration
        # worse.  In this example, moving left would put A deeper inside B, so the orientation is
        # correct.
        # To sort this out, compute two distances: the distance from the end of shape A to the
        # beginning of shape B, and the distance from the end of shape B to the beginning of shape
        # A.  In the simple separated case, the "inner" distance will be positive and the "outer"
        # distance will be negative, so whichever is greater tells us the order.
        #      ....AAAAAAA..........BBBBB.....
        #                |→→→→→→→→→→|
        #          |←←←←←←←←←←←←←←←←←←←←|
        # Here, A→B (inner) is positive and B→A (outer) is negative, so A comes first and the axis
        # needs flipping.
        # Handily, this approach still works for overlaps:
        #      ....BBBBBBBBBBB&&&&&&&&&&&&&BBB.....
        #          |←←←←←←←←←←←←←←←←←←←←←←|
        #                     |←←←←←←←←←←←←←←|
        # Now both are negative, but the "right" distance is shorter (less negative, so larger!),
        # so B comes first and no flip is necessary.

        # Take the left and right differences, and figure out whether to flip.
        dist_left = zero_trim(min2 - max1)
        dist_right = zero_trim(min1 - max2)
        if dist_left >= dist_right:
            # This shape (1) appears first, so flip, and use the left distance
            inner_dist, outer_dist = dist_left, dist_right
            fullaxis = -fullaxis
        else:
            # Other way around
            inner_dist, outer_dist = dist_right, dist_left

        # Projection of movement onto the axis, in axis units.  This is negative if we're moving
        # closer, positive if we're separating
        projection = zero_trim(self.attempted * fullaxis)

        # Stop here for several cases where we now know the shapes can never collide:
        # The shapes are exactly touching (which doesn't count as a collision), and moving apart.
        # XXX why does this not count, but "slight overlap => move apart and become free" does?
        if inner_dist == 0 and projection > 0:
            return False
        # The shapes are already separated, and not moving closer together.
        elif inner_dist > 0 and projection >= 0:
            return False
        # The shapes are moving together, but they won't meet.
        # (Both inner_dist and projection are dot products with movement, i.e., the same units.)
        elif zero_trim(inner_dist + projection) > 0 and projection < 0:
            return False

        # Time to track whether this axis is better than any seen so far, where "best" means the
        # greatest distance (as a fraction of movement along that axis) before we hit the other
        # shape.  The SAT states that we only overlap if we overlap along every axis, so we only
        # touch the other shape once the largest gap has been closed.
        # Note that if the shapes do turn out to be overlapping already, the rules change a bit:
        # the "best" axis is any that has the minimum *absolute* distance to separate them.
        is_best_axis = False      # i.e., new >= old
        is_new_best_axis = False  # i.e., new > old

        if projection == 0:
            # Projection of zero means the movement is perpendicular to this axis, and this shape
            # can move arbitrarily far without changing their distance.  That doesn't really tell
            # us anything, and we need other axes to know when we'll touch or separate.
            if inner_dist == 0:
                # Ah!  The shapes are touching, at least on this axis, which makes it definitively
                # the best one.  They cannot possibly be overlapping, because they don't overlap
                # along this axis, and if they're separated then we'll early-return later.
                # So we can safely assume they are touching and can freely slide along each other.
                is_best_axis = True
                is_new_best_axis = True
                self._have_slide_axis = True
        else:
            # Four cases remain: moving closer (projection < 0, inner_dist anything),
            # or overlapping and separating (projection > 0, inner_dist < 0).

            # Find the distance between the shapes as a fraction of movement.  In other words: what
            # multiple of 'movement' would this shape need to make to be touching the other?  (For
            # overlaps, this might be negative!)  Do this for both inner and outer contact.
            # Note that while we can't divide vectors, we can dot them against a common axis and
            # divide the results; effectively this is (separation * fullaxis / movement * fullaxis).
            # (The sign change is because inner_dist is the size of the gap, so it's positive when
            # we're separated, but inner_sep points towards them, so it's negative.)
            inner_fraction = zero_trim(inner_dist / -projection)
            outer_fraction = zero_trim(outer_dist / projection)
            # Normally, this shape would be moving towards the other, or we would've early returned
            # above.  But in the overlap case that the shapes are moving *apart*, movement is
            # backwards and the order in which inner/outer contact happens is reversed, so those
            # fractions need to be swapped.
            # XXX wait, but effectively i already did a swap to distinguish inner from outer above, but
            # now i swap them again...?
            if projection > 0:
                inner_fraction, outer_fraction = outer_fraction, inner_fraction

            self.contact_end = min(outer_fraction, self.contact_end)

            # Check whether this is the best axis so far, remembering that nothing can beat a slide
            # axis
            if not self._have_slide_axis:
                # Do a little handwaving to handle float precision issues
                d = inner_fraction - self.contact_start
                is_new_best_axis = d > EPSILON
                is_best_axis = d > -EPSILON
            self.contact_start = max(inner_fraction, self.contact_start)

        # Track the maximum distance between the shapes, in world units, independent of movement.
        # For separate shapes, this isn't new information.  For touching shapes, this is zero,
        # which is more helpful than the inner fraction (which would be inf/nan).  For overlapping
        # shapes, this tells us where the shortest absolute overlap is.
        real_distance = zero_trim(inner_dist / axis_length)
        # If we overlap /so far/, stick with the overlap rules: shallowest overlap wins
        if self.distance < 0 and real_distance < 0:
            d = real_distance - self.distance
            is_new_best_axis = d > EPSILON
            is_best_axis = d > -EPSILON
        self.distance = max(real_distance, self.distance)
        # XXX but wait, this doesn't tell us the distance axis...?

        # At last, if this is the best axis, update all the interesting stuff
        if is_best_axis:
            # If this is a NEW best axis (not a tie), then everything we've found so far is bogus;
            # throw it away
            if is_new_best_axis:
                self.left_normal = None
                self.right_normal = None
                self.left_normal_dot = -math.inf
                self.right_normal_dot = -math.inf
                self.contact_type = -1

            # Update whether we're trying to move closer or pull apart.  (The latter can only
            # happen with overlaps.)  In the case of a tie, moving closer trumps sliding, etc.
            if projection < 0:
                self.contact_type = max(1, self.contact_type)
            elif projection > 0:
                self.contact_type = max(-1, self.contact_type)
            else:
                self.contact_type = max(0, self.contact_type)

            # Update normals.  If it's facing away from us, it ain't a normal.
            if projection <= 0:
                # Determine if this surface is on our left or right using a cross product.  LÖVE's
                # coordinate system points down, so a negative cross product means the normal
                # points to the LEFT, which means the surface is on the RIGHT, and vice versa.
                # FIXME this doesn't correctly assign normals when motionless and
                # touching a corner, because the cross product comes out to zero
                # both times...  but that /feels/ well-defined in almost all cases...
                cross = zero_trim(self.attempted @ fullaxis)
                # Use the normal on each side with the greatest dot product with movement, i.e.
                # the one that faces the most towards us and thus restricts our movement the most
                unit_projection = projection / axis_length
                if cross >= 0 and unit_projection > self.left_normal_dot:
                    self.left_normal = fullaxis
                    self.left_normal_dot = unit_projection
                if cross <= 0 and unit_projection > self.right_normal_dot:
                    self.right_normal = fullaxis
                    self.right_normal_dot = unit_projection

"""
Implementations of various collision shapes and geometric methods on them.
This is where the magic happens.
"""

# Aggressively de-dupe these extremely common normals
XPOS = Vector(1, 0)
YPOS = Vector(0, 1)


# Base class for collision shapes.  Note that shapes remember their origin,
# the point that was 0, 0 when they were initially defined, even as they're
# moved around; games can use this point as e.g. a position anchor.
# TODO the origin is actually not very well handled atm
class Shape:
    # Current position of the origin
    offset = None

    # These are part of an optimization that works especially well for two
    # Boxes; by keeping these normals out of the usual returned normals list,
    # they only need to be checked once (even if they exist for both shapes),
    # and they don't need to be normalized either
    has_vertical_normal = False
    has_horizontal_normal = False

    _blockmap = None

    def __init__(self):
        self.offset = Vector()

    def __repr__(self):
        return "<Shape>"

    # Pickle: Drop any mention of the blockmap and its thicket of weak references.
    # This link SHOULD be restored by the map's __setstate__.
    # XXX won't happen for unusual uses of the blockmap though...
    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop('_blockmap', None)
        return state

    # Rollback: Again, don't try to save the blockmap.
    nosave = {
        '_blockmap',
    }

    # Return a copy of this shape.
    # Must be implemented in subtypes!
    def clone(self):
        new = self._clone()
        new.offset = self.offset.clone()
        return new

    def _clone(self):
        raise NotImplementedError

    def commit_offset(self):
        self.offset = Vector()

    # Blockmap API
    # No need to override these.

    @property
    def blockmap(self):
        if self._blockmap:
            return self._blockmap()
        else:
            return None

    # Remember that I'm part of the given Blockmap.
    def remember_blockmap(self, blockmap):
        if self.blockmap:
            self.blockmap.remove(self)
        self._blockmap = weakref.ref(blockmap)

    # Forget that I'm part of the given Blockmap.
    # XXX goofy-ass api
    def forget_blockmap(self, blockmap):
        self._blockmap = None

    # Update my position in each Blockmap I'm part of.
    def update_blockmaps(self):
        if self.blockmap:
            self.blockmap.update(self)


    # Geometry API

    # Return our bounding box as x0, x1, y0, y1.
    # Must be overridden in subtypes!
    def bbox(self):
        raise NotImplementedError

    # Return a bbox extended along a movement vector, i.e. to enclose all space it
    # might possibly cross along the way.
    def extended_bbox(self, dx, dy):
        x0, y0, x1, y1 = self.bbox()

        dx = dx or 0
        dy = dy or 0
        if dx < 0:
            x0 += dx
        elif dx > 0:
            x1 += dx
        if dy < 0:
            y0 += dy
        elif dy > 0:
            y1 += dy

        return x0, y0, x1, y1

    # Return the center of this shape as x, y.
    # Not (currently?) guaranteed to be exact; the default implementation, which
    # is fine, returns the center of the bounding box.
    def center(self):
        x0, y0, x1, y1 = self.bbox()
        return (x0 + x1) / 2, (y0 + y1) / 2

    # Draw this shape using the LÖVE graphics API.  Mode is either 'fill' or
    # 'line', as for LÖVE.
    # Generally only used for debugging, but should be implemented in subtypes.
    # Shouldn't change color or otherwise do anything weird to the draw state.
    def draw(self, mode):
        raise NotImplementedError


    # Mutation API

    # Return a new shape that's been flipped horizontally, across its origin.
    def flipx(self, axis):
        raise NotImplementedError

    # Move this shape by some amount.
    # Must be implemented in subtypes, must keep offset updated, and MUST call
    # update_blockmaps!
    # FIXME unclear whether this is supposed to physically move the original
    # coordinates or remember them as an offset or what
    def move(self, dx, dy):
        raise NotImplementedError

    # Move this shape's origin to an absolute position.
    # Default implementation converts the position to relative and calls move().
    # XXX offset is really the anchor it seems like?
    def move_to(self, pt):
        self.move(pt - self.offset)


    # Collision API

    # Return a list of this shape's normals as Vectors.  For pathological cases
    # (like Circle), the other shape and the direction of movement are also
    # provided; in particular, movement is always given as though the other shape
    # were moving towards this one.
    # Note that these DO NOT need to be unit vectors, and in fact unit vectors are
    # discouraged!  Use those big ol' nice numbers; collision code will normalize
    # when necessary.
    # Must be implemented in subtypes!
    # XXX this specifically does NOT include the x/y axes...
    def normals(self, other, movement):
        raise NotImplementedError

    # Given a start point and a direction (both Vectors), return the first point
    # on this shape that the ray intersects and its dot product with the ray
    # direction.
    # Must be implemented in subtypes!
    # TODO unclear what the behavior should be if the ray starts inside the shape
    def intersection_with_ray(self, start, direction):
        raise NotImplementedError

    # Project this shape's outline onto an axis given by a Vector (which doesn't
    # have to be a unit vector), by taking the dot product of its extremes with
    # the axis, and return:
    #   min_dot, max_dot, min_point, max_point
    # This is used in sweep_towards along with the Separating Axis Theorem to do
    # the core of collision detection.
    # Must be implemented in subtypes!
    def project_onto_axis(self, axis):
        raise NotImplementedError

    # Attempt to slide this shape along the given movement vector towards some other shape.  Return a
    # Collision object representing the kind of collision or touch that results.  Return nil if the
    # shapes don't come into contact, including if they're initially touching but then move apart.
    # This is the core of collision detection, and is called by Collider:sweep().
    # This method has absolutely no opinion on whether or not the other shape should stop this one; it
    # only reports the effects of the movement.  Blocking is handled by arguments to Collider:sweep().
    # Note that the shape isn't actually moved; the movement is only simulated.
    # FIXME couldn't there be a much simpler version of this for two AABBs?  maybe not since we do
    # still have to check the move normal and calculate all this other stuff
    # FIXME incorporate the improvements i made when porting this to rust
    # FIXME maybe write a little benchmark too
    def sweep_towards(self, other, movement):
        # We cannot possibly collide if the bboxes don't and won't overlap
        ax0, ay0, ax1, ay1 = self.extended_bbox(movement.x, movement.y)
        bx0, by0, bx1, by1 = other.bbox()
        if ax1 + EPSILON < bx0 or bx1 + EPSILON < ax0 or ay1 + EPSILON < by0 or by1 + EPSILON < ay0:
            return

        # Use the separating axis theoreom, which essentially says that two shapes overlap iff they
        # appear to overlap from every angle.
        # More rigorously: using every normal of both shapes in turn as an "axis", project the shapes
        # onto that axis, by taking the dot product of the vertices with the axis.  The result will be
        # a segment, and if those segments overlap, the shapes overlap on that axis.  Visually,
        # consider the projection of these two boxes onto the x/y axes:
        #
        #          +-----+ → → → → → → → → → A
        #          |  A  |       +---+       & (both)
        #          +-----+ → → → | B | → → → & (both)
        #           ↓ ↓ ↓        +---+       B
        #           ↓ ↓ ↓         ↓ ↓        .
        #      ....AAAAAAA.......BBBBB.....
        #
        # Here, the shapes appear to overlap when projected onto the vertical axis (or, if you like,
        # when looking at them from the left side with the vertical axis as a "wall" behind them), but
        # they DON'T overlap on the horizontal axis, so they must not overlap!  It really is that
        # simple, just with some vector math involved.
        # This code gets a little fancier: it examines the SIZE of the separation between the shapes to
        # figure out what happens when this shape moves some distance towards the other.  Instead of
        # merely looking for ANY gap, this code looks for the BEST gap (and associated axis), where
        # "best" means "has the greatest distance along the movement vector".
        # One further wrinkle: if the shapes do overlap, then there won't be a "best" gap, or any gap
        # at all.  In that case, the "best axis" is the one along which the shapes overlap the LEAST:
        #          +----+
        #          | +--*----+
        #          +-*--+    |
        #            +-------+
        # Here, the best axis is the vertical axis, where the shapes only overlap by an absolute
        # distance of 1, versus 3 for the horizontal axis.
        # Got all that?  Great, let's go!
        collision = Collision(self, other, movement)

        # Collect the axes (i.e., normals) from both shapes.  As an optimization for the very common
        # case of boxes hitting boxes, horizontal and vertical normals are specifically checked for, so
        # they're only tried once.  The move normal is necessary to take into account, well, movement;
        # otherwise there's no way for the SAT to know that a box could move diagonally /past/ another
        # box without hitting it, because they appear to collide both horizontally and vertically.
        if self.has_horizontal_normal or other.has_horizontal_normal or movement.x == 0:
            if collision.sweep_along_axis(XPOS) is False:
                return
        if self.has_vertical_normal or other.has_vertical_normal or movement.y == 0:
            if collision.sweep_along_axis(YPOS) is False:
                return
        if movement.x != 0 and movement.y != 0:
            if collision.sweep_along_axis(movement.perpendicular()) is False:
                return
        for normal in self.normals(other, -movement):
            if collision.sweep_along_axis(normal) is False:
                return
        for normal in other.normals(self, movement):
            if collision.sweep_along_axis(normal) is False:
                return

        return collision

    # Given a point and a projection axis resulting from collision detection, find
    # the edge in this shape containing that point that collapses to a single
    # point on the axis, and return it as start_point, end_point.  The returned
    # points should be in clockwise order.
    # This is used by Collision to find contact regions.
    # The point passed in should be a Vector object belonging to this shape, if
    # possible.  Some shapes, like Polygon, rely on this to quickly find the
    # point.
    # Must be implemented in subtypes!
    def find_edge(self, start_point, axis):
        raise NotImplementedError


# --------------------------------------------------------------------------------------------------
# Polygon: An arbitrary (CONVEX) polygon

class PolygonShape(Shape):

    # FIXME i think this blindly assumes clockwise order
    def __init__(self, points):
        super().__init__()
        self.x0 = points[0].x
        self.y0 = points[0].y
        self.x1 = points[0].x
        self.y1 = points[0].y
        self.points = [points[0]]
        for pt in points[1:]:
            self.points.append(pt)
            self.x0 = min(self.x0, pt.x)
            self.x1 = max(self.x1, pt.x)
            self.y0 = min(self.y0, pt.y)
            self.y1 = max(self.y1, pt.y)
        self._generate_normals()

    def _clone(self):
        # TODO just copy the normals?  what about offset??
        return type(self)(self.points)

    def __repr__(self):
        point_reprs = [repr((pt.x, pt.y)) for pt in self.points]
        return f"<{type(self).__name__} {', '.join(point_reprs)}>"

    # Return a flat list of this Polygon's coordinates, i.e.:
    # {x0, y0, x1, y1, x2, y2, ...}
    # Mostly used for passing to APIs like love.graphics.polygon.
    def to_coords(self):
        coords = []
        for pt in self.points:
            coords.append(pt.x)
            coords.append(pt.y)
        return coords

    def flipx(self, axis):
        return PolygonShape([
            Vector(axis * 2 - pt.x, pt.y) for pt in reversed(self.points)
        ])

    def _generate_normals(self):
        self._normals = []
        prev_point = self.points[-1]
        for pt in self.points:
            # Note that this assumes points are given clockwise
            normal = (prev_point - pt).perpendicular()
            prev_point = pt

            if normal.is_zero():
                # Ignore zero vectors (where did you even come from)
                pass
            elif normal.x == 0:
                self.has_vertical_normal = True
            elif normal.y == 0:
                self.has_horizontal_normal = True
            else:
                self._normals.append(normal)

    def bbox(self):
        return self.x0, self.y0, self.x1, self.y1

    def move(self, d):
        self.offset += d
        self.x0 = self.x0 + d.x
        self.x1 = self.x1 + d.x
        self.y0 = self.y0 + d.y
        self.y1 = self.y1 + d.y
        for i, pt in enumerate(self.points):
            self.points[i] = pt + d
        self.update_blockmaps()

    def center(self):
        # TODO uhh
        return (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2

    def normals(self, shape, movement):
        return self._normals

    # TODO implement this for other types
    def intersection_with_ray(self, start, direction):
        perp = direction.perpendicular()
        # TODO could save a little effort by passing these in too, maybe
        startdot = start * direction
        startperpdot = start * perp
        pt0 = self.points[-1]
        dot0 = pt0 * perp
        minpt = None
        mindot = math.inf
        for point in self.points:
            pt = None
            pt1 = point
            dot1 = pt1 * perp
            if dot0 == dot1:
                # This edge is parallel to the ray.  If it's also collinear to the
                # ray, figure out where it hits
                if dot0 == startperpdot:
                    startdot = start * direction
                    ldot0 = pt0 * direction
                    ldot1 = pt1 * direction
                    if (ldot0 <= startdot and startdot <= ldot1) or (ldot1 <= startdot and startdot <= ldot0):
                        # Ray starts somewhere inside this line, so the start
                        # point must be the closest point
                        return start, 0
                    elif ldot0 < startdot and ldot1 < startdot:
                        # Ray starts after this line and misses it entirely;
                        # do nothing
                        pass
                    elif ldot0 < ldot1:
                        pt = pt0
                        dot = ldot0
                    else:
                        pt = pt1
                        dot = ldot1
            elif (dot0 <= startperpdot and startperpdot <= dot1) or (dot1 <= startperpdot and startperpdot <= dot0):
                pt = pt0 + (pt1 - pt0) * (startperpdot - dot0) / (dot1 - dot0)
                dot = pt * direction
            if pt:
                if dot >= startdot and dot < mindot:
                    mindot = dot
                    minpt = pt
            pt0 = pt1
            dot0 = dot1
        # TODO i feel like this doesn't really do the right thing if the start
        # point is inside the poly?  should it, i dunno, return the point instead,
        # since that's the first point where the ray intersects the polygon itself
        # rather than an edge?
        return minpt, mindot

    def project_onto_axis(self, axis):
        mindot = axis * self.points[0]
        maxdot = mindot
        for pt in self.points[1:]:
            dot = axis * pt
            mindot = min(mindot, dot)
            maxdot = max(maxdot, dot)
        return mindot, maxdot

    """
    # Note that the point passed in MUST belong to the polygon!
    def find_edge(start_point, axis)
        local n
        for i, point in ipairs(self.points) do
            # NOTE: This is very naughty, but it does a bit of magic: when the
            # collision code returns one of our points, this will still be able to
            # find it, even if the polygon has moved in the meantime (because
            # movement mutates our points)!
            if rawequal(point, start_point) then
                n = i
                break
            end
        end
        if not n then
            error("Can't find an edge")
        end

        local first = start_point
        local second = start_point
        local dot = start_point * axis
        local pt
        pt = self.points[(n - 1 - 1) % #self.points + 1]
        if abs(pt * axis - dot) < EPSILON then
            first = pt
        end
        pt = self.points[(n + 1 - 1) % #self.points + 1]
        if abs(pt * axis - dot) < EPSILON then
            second = pt
        end

        return first, second
    end
    """


# An AABB, i.e., an unrotated rectangle
class BoxShape(PolygonShape):
    # Handily, an AABB only has two normals: the x and y axes
    has_vertical_normal = True
    has_horizontal_normal = True
    _normals = ()

    def __init__(self, x, y, width, height):
        super().__init__([Vector(x, y), Vector(x + width, y), Vector(x + width, y + height), Vector(x, y + height)])
        self.width = width
        self.height = height

    def _clone(self):
        return BoxShape(self.x0, self.y0, self.width, self.height)

    def __repr__(self):
        return f"<{type(self).__name__} ({self.x0:.2f}, {self.y0:.2f}) to ({self.x0 + self.width:.2f}, {self.y0 + self.height:.2f})>"

    def flipx(self, axis):
        return BoxShape(axis * 2 - self.x0 - self.width, self.y0, self.width, self.height)

    def _generate_normals(self):
        pass

    def center(self):
        return self.x0 + self.width / 2, self.y0 + self.height / 2

    def project_onto_axis(self, axis):
        # AABBs report the unit vectors as their axes, and if those end up here,
        # we already know what the projection will be: it's just the x or y
        # coordinates of our bounding boxes.
        if axis == XPOS:
            return self.x0, self.x1
        elif axis == YPOS:
            return self.y0, self.y1
        else:
            return super().project_onto_axis(axis)


####################################################################################################
# Blockmap

class Blockmap(python_object):
    def __init__(self, blocksize, *, margin=None):
        self.blocksize = blocksize
        if margin is None:
            self.margin = blocksize / 128
        else:
            self.margin = margin
        self.blocks = {}
        self.bboxes = weakref.WeakKeyDictionary()
        self.min_x = math.inf
        self.max_x = -math.inf
        self.min_y = math.inf
        self.max_y = -math.inf

    def to_block_units(self, x, y):
        return int(x / self.blocksize), int(y / self.blocksize)

    def block(self, x, y):
        return self.raw_block(*self.to_block_units(x, y))

    def raw_block(self, a, b):
        key = (a, b)
        if key in self.blocks:
            return self.blocks[key]
        else:
            block = weakref.WeakSet()
            self.blocks[key] = block
            return block

    def add(self, obj):
        obj.remember_blockmap(self)
        x0, y0, x1, y1 = obj.bbox()

        # Pad the bbox very slightly, so that e.g. objects lying exactly on a grid
        # line count as being in both cells.  Helps avoid literal edge and corner
        # cases when trying to find objects.
        x0 = x0 - self.margin
        y0 = y0 - self.margin
        x1 = x1 + self.margin
        y1 = y1 + self.margin

        a0, b0 = self.to_block_units(x0, y0)
        a1, b1 = self.to_block_units(x1, y1)
        for a in range(a0, a1 + 1):
            for b in range(b0, b1 + 1):
                self.raw_block(a, b).add(obj)
        # XXX why not store as blocks
        self.bboxes[obj] = (x0, y0, x1, y1)

        self.min_x = min(self.min_x, x0)
        self.max_x = max(self.max_x, x1)
        self.min_y = min(self.min_y, y0)
        self.max_y = max(self.max_y, y1)

    def remove(self, obj):
        obj.forget_blockmap(self)
        if obj not in self.bboxes:
            return
        x0, y0, x1, y1 = self.bboxes[obj]
        a0, b0 = self.to_block_units(x0, y0)
        a1, b1 = self.to_block_units(x1, y1)
        for a in range(a0, a1 + 1):
            for b in range(b0, b1 + 1):
                block = self.raw_block(a, b)
                block.discard(obj)
                if not block:
                    del self.blocks[a, b]
        del self.bboxes[obj]

    def update(self, obj):
        # XXX could be more efficient i guess
        self.remove(obj)
        self.add(obj)

    def neighbors(self, obj, dx, dy):
        x0, y0, x1, y1 = obj.extended_bbox(dx, dy)

        # XXX could put the wiggle margin here and save some effort for grid-aligned objects, though
        # raycast behavior would need touching up for when a ray goes along a line or through a corner
        a0, b0 = self.to_block_units(x0, y0)
        a1, b1 = self.to_block_units(x1, y1)
        ret = set()
        for a in range(a0, a1 + 1):
            for b in range(b0, b1 + 1):
                key = (a, b)
                if key in self.blocks:
                    ret.update(self.blocks[key])

        # Objects do not neighbor themselves
        ret.discard(obj)

        return ret

    # Casts a ray from the given point in the given direction.  Returns a list of
    # {a, b} pairs containing coordinates of all the blocks the ray passes
    # through, in order.
    # TODO i'd love if this were an iterator, but turning the loops into closures is a bit ugly
    def raycast(self, x, y, dx, dy):
        # TODO if the ray starts outside the grid (extremely unlikely), we should
        # find the point where it ENTERS the grid, otherwise the 'while'
        # conditions below will stop immediately
        a, b = self.to_block_units(x, y)

        if dx == 0 and dy == 0:
            # Special case: the ray goes nowhere, so only return this block
            return [(a, b)]

        # Use a modified Bresenham.  Use mirroring to move everything into the
        # first quadrant, then split it into two octants depending on whether dx
        # or dy increases faster, and call that the main axis.  Track an "error"
        # value, which is the (negative) distance between the ray and the next
        # grid line parallel to the main axis, but scaled up by dx.  Every
        # iteration, we move one cell along the main axis and increase the error
        # value by dy (the ray's slope, scaled up by dx); when it becomes
        # positive, we can subtract dx (1) and move one cell along the minor axis
        # as well.  Since the main axis is the faster one, we'll never traverse
        # more than one cell on the minor axis for one cell on the main axis, and
        # this readily provides every cell the ray hits in order.
        # Based on: http://www.idav.ucdavis.edu/education/GraphicsNotes/Bresenhams-Algorithm/Bresenhams-Algorithm.html

        # Setup: map to the first quadrant.  The "offsets" are the distance
        # between the starting point and the next grid point.
        step_a = 1
        offset_x = 1 - (x / self.blocksize - a)
        if dx < 0:
            dx = -dx
            step_a = -step_a
            offset_x = 1 - offset_x
        # Zero offset means we're on a grid line, so we're actually a full cell
        # away from the next grid line
        if offset_x == 0:
            offset_x = 1
        step_b = 1
        offset_y = 1 - (y / self.blocksize - b)
        if dy < 0:
            dy = -dy
            step_b = -step_b
            offset_y = 1 - offset_y
        if offset_y == 0:
            offset_y = 1

        err = dy * offset_x - dx * offset_y

        results = []
        min_a, min_b = self.to_block_units(self.min_x, self.min_y)
        max_a, max_b = self.to_block_units(self.max_x, self.max_y)
        if dx > dy:
            # Main axis is x/a
            while min_a <= a and a <= max_a and min_b <= b and b <= max_b:
                results.append((a, b))

                if err > 0:
                    err = err - dx
                    b = b + step_b
                    results.append((a, b))
                err = err + dy
                a = a + step_a
        else:
            err = -err
            # Main axis is y/b
            while min_a <= a and a <= max_a and min_b <= b and b <= max_b:
                results.append((a, b))

                if err > 0:
                    err = err - dy
                    a = a + step_a
                    results.append((a, b))
                err = err + dx
                b = b + step_b

        return results


####################################################################################################
# Collider

class Collider(python_object):
    def __init__(self, blocksize):
        # Weak map of shapes to their "owners", where "owner" can mean anything
        self.shapes = weakref.WeakValueDictionary()
        self.blockmap = Blockmap(blocksize)

    # Pickle: Something has gone wrong if we end up in one
    def __getstate__(self):
        raise NotImplementedError

    def add(self, shape, owner=None):
        self.blockmap.add(shape)
        self.shapes[shape] = owner

    def remove(self, shape):
        self.blockmap.remove(shape)
        self.shapes.pop(shape, None)

    def get_owner(self, shape):
        return self.shapes.get(shape)

    # Sort collisions in the order we come into contact with them
    # FIXME can this be made deterministic in the case of ties?  order added to the collider, maybe?
    @staticmethod
    def _collision_sort_key(c):
        return (
            c.contact_start,
            # In the case of a tie, prefer overlaps first, since we're "more" touching them
            not c.overlapped,
        )

    def sweep(self, shape, attempted, pass_callback=None):
        """Perform sweep/continuous collision detection: attempt to move the given shape the given
        distance, and return everything it would hit, in order.  If a callback is provided, it'll be
        called with each collision in order; if it returns falsey, the shape won't try to move any
        further.  The return value is available on the returned Collisions as 'passable'.
        The callback may also return one of two special strings:
        - "retry" means the callback altered the other shape in some way, and this specific
          collision should be retried.  This is useful for e.g. pushable objects.  A returned
          Collision should never have this as its 'passable', since the retried collision will
          replace it.
        - "slide" means the other object is considered solid, but doesn't block this one because the
          movement is a slide.  This function has no special handling for "slide" (treating it
          simply as true), but it's used in Collision:slide_along_normals() and may be helpful in
          game code.
        Note that if no callback is provided, the default behavior is to assume nothing is blocking!
        Also note that if the callback returns False, but the movement is a slide, the value 'slide'
        is used instead.
        Returns the successful movement and a table mapping encountered shapes to the resulting
        Collision.
        """
        if shape is None:
            raise RuntimeError("Can't sweep None")
        if not pass_callback:
            def pass_callback(collision):
                return True

        collisions = []
        neighbors = self.blockmap.neighbors(shape, attempted.x, attempted.y)
        for neighbor in neighbors:
            collision = shape.sweep_towards(neighbor, attempted)
            if collision:
                collisions.append(collision)

        # Look through the objects we'll hit, in the order we'll /touch/ them, and
        # stop at the first that blocks us
        collisions.sort(key=self._collision_sort_key)
        allowed_fraction = None
        seen = set()
        hits = []
        our_owner = self.get_owner(shape)
        for i, collision in enumerate(collisions):
            # Put owners on the collision, so they're available to the callback
            collision.our_owner = our_owner
            collision.their_owner = self.get_owner(collision.their_shape)

            # If we've already hit something, and this collision is further away, stop here.  (This
            # means we call the callback for ALL of a set of shapes the same distance away, even if
            # the first one blocks us.)
            if allowed_fraction is not None and allowed_fraction < collision.contact_start:
                break

            # Check if the other shape actually blocks us
            passable = pass_callback(collision)
            if passable == 'retry':
                # Special case: the other object just moved, so keep moving and re-evaluate when we
                # hit it again.  Useful for pushing.
                if i > 1 and collisions[i - 1].their_shape is collision.their_shape:
                    # To avoid loops, don't retry a shape twice in a row
                    passable = False
                else:
                    new_collision = shape.sweep_towards(collision.their_shape, attempted)
                    if new_collision:
                        for j in range(i + 1, len(collisions) + 2):
                            if j > len(collisions) or self._collision_sort_key(collisions[j]) >= self._collision_sort_key(new_collision):
                                collisions.insert(j, new_collision)
                                break

            # Special case, important for slide_along_normals and other cases: if the object is
            # solid but this is a slide, it's still passable
            # FIXME i think this should be split into two properties
            if not passable and collision.contact_type == 0:
                passable = 'slide'
            collision.passable = passable

            # If we're hitting the object and it's not passable, mark this as the furthest we can
            # go, and we'll stop when we see something further
            if not passable:
                # Overlaps report a negative start, but we're already at zero, so
                allowed_fraction = max(0, collision.contact_start)

            # Log contacts in the order we encounter them
            # FIXME should this use owner instead?  should we just return collisions instead of building a new list?
            if collision.their_shape not in seen:
                seen.add(collision.their_shape)
                hits.append(collision)

        if allowed_fraction is None or allowed_fraction >= 1:
            # Nothing stands in our way, so allow the full movement
            successful = attempted
            allowed_fraction = 1
        else:
            successful = attempted * allowed_fraction

        # Tell all the collisions about the movement results
        # TODO maybe this belongs on a "set of collisions" type?
        for collision in hits:
            collision.successful = successful
            collision.success_fraction = allowed_fraction

            # Mark whether we're still touching the thing
            if abs(allowed_fraction - collision.contact_start) < EPSILON or \
                    abs(allowed_fraction - collision.contact_end) < EPSILON:
                # Exactly at contact_start/end means we should be touching
                collision.success_state = 0
            elif allowed_fraction < collision.contact_start or allowed_fraction > collision.contact_end:
                # Outside the contact range, we're not touching any more
                collision.success_state = 1
            else:
                # Otherwise, we're in the middle, which means we're overlapping...  unless this is a
                # slide
                if not collision.overlapped and collision.contact_type == 0:
                    collision.success_state = 0
                else:
                    collision.success_state = -1

        return successful, hits

    # TODO maybe rename slide as cast, and use some of these ideas to early-exit
    # FIXME there are actually THREE kinds of objects of interest: ignore, return, and stop the ray!  this can't do the latter atm
    def raycast(self, start, direction, distance=None, filter_func=None):
        """ Fires a ray from the given point in the given direction.  Each candidate shape is passed
        to the filter callback (not necessarily in order!), which returns true to continue examining
        the shape or false to skip it.

        Distance may be a cap on how far the ray can travel, given in multiples of the direction
        vector, NOT in units!  (Of course, if direction is a unit vector, these are equivalent.)  It
        may also be None.  Note that objects passed to the filter callback may be outside the
        desired range, since the filter callback is used to skip the math that determines how far
        away it is!

        Returns the nearest object hit and the closest point of contact.

        DO NOT add, remove, or alter any shapes from the callback function, or the results will be
        undefined.
        """
        # TODO this, too, could be an iterator!  although the filter function is still nice
        if not filter_func:
            def filter_func(actor):
                return True

        nearest_dot = math.inf
        nearest_point = None
        nearest_shape = None
        seen_shapes = set()
        for a, b in self.blockmap.raycast(start.x, start.y, direction.x, direction.y):
            # TODO would be nice to break early when we reach a block that's definitely outside the
            # distance range, but that's a little fiddly since the nearest corner of the block
            # depends on the direction
            block = self.blockmap.raw_block(a, b)
            for shape in block:
                # TODO this doesn't work so good if there's no owner!  but that should be
                # vanishingly rare now.  maybe only occurs when hitting either a loose polygon or
                # the edge of the map?
                if shape not in seen_shapes and filter_func(self.get_owner(shape)):
                    pt, dot = shape.intersection_with_ray(start, direction)
                    if dot < nearest_dot:
                        nearest_dot = dot
                        nearest_point = pt
                        nearest_shape = shape
                seen_shapes.add(shape)

            # If the closest hit point we've seen is inside the block we just checked, then nothing
            # can be closer, and we're done
            if nearest_point:
                nearest_a, nearest_b = self.blockmap.to_block_units(
                    nearest_point.x, nearest_point.y)
                if a == nearest_a and b == nearest_b:
                    break

        #table.insert(game.debug_rays, {start, direction, distance, nearest_point, blocks})

        if distance:
            # This is the dot product with the most distant acceptable point
            maximum_dot = (start + direction * distance) * direction
            if nearest_dot > maximum_dot:
                return None, None

        return nearest_shape, nearest_point
