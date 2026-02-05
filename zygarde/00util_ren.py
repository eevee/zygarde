"""Tiled JSON map parser."""

"""renpy
init -100 python in zygarde:
"""

from collections import namedtuple
import math
import numbers

class Vector(namedtuple('Vector', ('x', 'y'))):
    __slots__ = ()

    def __new__(cls, x=0., y=None):
        if isinstance(x, Vector):
            # Vectors are immutable so there's nothing to do!
            return x
        elif isinstance(x, tuple):
            assert y is None
            return super().__new__(cls, *x)
        else:
            if y is None:
                y = x
            return super().__new__(cls, x, y)

    def clone(self):
        # Immutable, so clone is a no-op
        return self

    def __repr__(self):
        return f"{type(self).__name__}({self.x!r}, {self.y!r})"

    def __eq__(self, other):
        if isinstance(other, Vector):
            return self.x == other.x and self.y == other.y
        else:
            return NotImplemented

    def __neg__(self):
        return type(self)(-self.x, -self.y)

    def __add__(self, other):
        return type(self)(self.x + other.x, self.y + other.y)

    def __sub__(self, other):
        return type(self)(self.x - other.x, self.y - other.y)

    def __mul__(self, other):
        if isinstance(other, Vector):
            # dot product
            return self.x * other.x + self.y * other.y
        elif isinstance(other, numbers.Real):
            return type(self)(self.x * other, self.y * other)
        else:
            return NotImplemented

    def __matmul__(self, other):
        if isinstance(other, Vector):
            # cross product
            return self.x * other.y - self.y * other.x
        else:
            return NotImplemented

    def __truediv__(self, other):
        if isinstance(other, numbers.Real):
            return type(self)(self.x / other, self.y / other)
        else:
            return NotImplemented

    def is_zero(self):
        return self.x == 0 and self.y == 0

    def is_almost_zero(self):
        return abs(self.x) < 1e-6 and abs(self.y) < 1e-6

    def length_sq(self):
        return self.x * self.x + self.y * self.y

    def length(self):
        return (self.x * self.x + self.y * self.y) ** 0.5

    def angle(self):
        return math.atan2(self.y, self.x)

    def perpendicular(self):
        return type(self)(-self.y, self.x)

    """
function vector:angleTo(other)
	if other then
		return atan2(self.y, self.x) - atan2(other.y, other.x)
	end
	return atan2(self.y, self.x)
end

function vector.permul(a,b)
	--assert(isvector(a) and isvector(b), "permul: wrong argument types (<vector> expected)")
	return new(a.x*b.x, a.y*b.y)
end

function vector.dist(a, b)
	--assert(isvector(a) and isvector(b), "dist: wrong argument types (<vector> expected)")
	local dx = a.x - b.x
	local dy = a.y - b.y
	return sqrt(dx * dx + dy * dy)
end

function vector.dist2(a, b)
	--assert(isvector(a) and isvector(b), "dist: wrong argument types (<vector> expected)")
	local dx = a.x - b.x
	local dy = a.y - b.y
	return (dx * dx + dy * dy)
end
"""

    def normalized(self):
        length = self.length()
        if length > 0:
            return type(self)(self.x / length, self.y / length)
        else:
            return self

    """
function vector:rotateInplace(phi)
	local c, s = cos(phi), sin(phi)
	self.x, self.y = c * self.x - s * self.y, s * self.x + c * self.y
	return self
end

function vector:rotated(phi)
	local c, s = cos(phi), sin(phi)
	return new(c * self.x - s * self.y, s * self.x + c * self.y)
end
"""

    def project_on(self, other):
        assert isinstance(other, Vector)
        # (self * v) * v / v:len2()
        s = (self.x * other.x + self.y * other.y) / (other.x * other.x + other.y * other.y)
        return type(self)(s * other.x, s * other.y)

    """
function vector:mirrorOn(v)
	--assert(isvector(v), "invalid argument: cannot mirror vector on " .. type(v))
	-- 2 * self:projectOn(v) - self
	local s = 2 * (self.x * v.x + self.y * v.y) / (v.x * v.x + v.y * v.y)
	return new(s * v.x - self.x, s * v.y - self.y)
end

-- ref.: http://blog.signalsondisplay.com/?p=336
function vector:trimInplace(maxLen)
	local s = maxLen * maxLen / self:len2()
	s = (s > 1 and 1) or math.sqrt(s)
	self.x, self.y = self.x * s, self.y * s
	return self
end

function vector:trimmed(maxLen)
	return self:clone():trimInplace(maxLen)
end


-- eevee additions
function vector:addi(v)
	self.x = self.x + v.x
	self.y = self.y + v.y
end

function vector:subi(v)
	self.x = self.x - v.x
	self.y = self.y - v.y
end

function vector:negi()
	self.x = -self.x
	self.y = -self.y
end

function vector:muli(n)
	self.x = self.x * n
	self.y = self.y * n
end

function vector:set(x, y)
	self.x = x or 0
	self.y = y or 0
end
"""


def is_polygon_convex(points):
    """Determine whether a SIMPLE polygon is convex, i.e. has no dents.

    Doesn't work for "polygons" where the edges cross each other, so don't do that.
    """
    # A simple polygon is convex iff the cross products of adjacent edge
    # vectors (in the same order) all have the same sign
    last_edge = points[1] - points[0]
    cross0 = (points[0] - points[-1]) @ last_edge

    for p, q in zip(points, points[1:]):
        next_edge = q - p
        if (last_edge @ next_edge) * cross0 < 0:
            return False
        last_edge = next_edge

    return True


def is_point_in_triangle(p, a, b, c):
    # A point is inside a triangle if, for each vertex, the point and that vertex are both on the
    # same side of the opposite edge.  Somehow, this means that.
    # via https://blackpawn.com/texts/pointinpoly/
    ba = b - a
    if ((p - a) @ ba) * ((c - a) @ ba) < 0:
        return False

    cb = c - b
    if ((p - b) @ cb) * ((a - b) @ cb) < 0:
        return False

    ac = a - c
    if ((p - c) @ ac) * ((b - c) @ ac) < 0:
        return False

    return True


def triangulate(points):
    # Fairly slow (quadratic at least) but hopefully not called too often, and at least I understand
    # it like this.
    # This is the "ear-clipping" algorithm: find ears (vertices whose two adjacent edges form
    # triangles that lie completely within the polygon), trim them off as a new triangle, and repeat
    # until no ears are left.

    # Trivial case: three points is a triangle
    n = len(points)
    if n <= 3:
        return [tuple(points)]

    # First, to find out whether individual vertices are concave or convex, we need to know the
    # winding order.  This computes (twice) the signed area, where the sign gives the order:
    twice_area = 0
    for i, p in enumerate(points):
        q = points[(i + 1) % n]
        twice_area += (q.x - p.x) * (q.y + p.y)
    if twice_area < 0:
        # The polygon is counterclockwise, so simply reverse it to make it clockwise
        points.reverse()

    def is_ear(i):
        # A vertex is an ear if its angle is < 180 and the segment between its adjacent vertices
        # (the third side of the triangle) lies entirely within the polygon.  That sounds hard to
        # test, but I *believe* an equivalent condition (for simple polygons) is that no other
        # vertex of the polygon is within that triangle.
        o = points[(i - 1) % n]
        p = points[i]
        q = points[(i + 1) % n]

        # With a clockwise polygon, the cross product of adjacent ordered segments is negative iff
        # the vertex in the middle is convex, so the first constraint is:
        if (p - o) @ (q - p) >= 0:
            return False

        # The second is unfortunately quadratic: test every other point for containment, except for
        # ourselves and our two neighbors
        for d in range(n - 3):
            r = points[(i + d + 2) % n]
            if is_point_in_triangle(r, o, p, q):
                return False

        # Both conditions pass, so we're an ear!
        return True

    # Now, still in the setup stage, we can construct a parallel list of ear-ness:
    ear_points = [is_ear(i) for i in range(n)]

    # And now just continue trimming off ears until we're left with a triangle.
    triangles = []
    original_points = list(points)
    while True:
        for i in range(n):
            if ear_points[i]:
                triangles.append((points[(i - 1) % n], points[i], points[(i + 1) % n]))
                points.pop(i)
                ear_points.pop(i)
                n -= 1

                # The two neighboring vertices just had one of their edges change, so their ear-ness
                # needs to be recalculated
                ear_points[(i - 1) % n] = is_ear((i - 1) % n)
                ear_points[i % n] = is_ear(i % n)  # was previously vertex i + 1

                break
        else:
            raise ValueError(f"During ear-clipping, polygon {points} (from {original_points}) has no ears, which is geometrically impossible")

        if n == 3:
            triangles.append(tuple(points))
            return triangles

