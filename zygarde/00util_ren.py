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
