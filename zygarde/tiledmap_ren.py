"""Tiled JSON map parser."""

"""renpy
init -100 python in zygarde:
"""

import bisect
import posixpath
# DO NOT generate windows paths for renpy or it will explode immediately
from pathlib import PurePosixPath
import warnings


class ObjectID(int):
    pass


def resolve_property(type_, value, source_path):
    if type_ == 'file' and source_path:
        return util.resolve_path(value, source_path, False)
    elif type_ == 'object':
        if value == 0:
            # This means nothing
            return None
        else:
            return ObjectID(value)
    else:
        return value


def extract_properties(propsdef, source_path):
    props = {}
    if 'properties' not in propsdef:
        pass
    elif 'propertytypes' in propsdef:
        # Old format: properties is a table, and types are separate
        for name, value in propsdef['properties'].items():
            props[name] = resolve_property(propsdef['propertytypes'].get(name), value, source_path)
    else:
        # New format: properties is a list of name/type/value
        for prop in propsdef['properties']:
            props[prop['name']] = resolve_property(prop['type'], prop['value'], source_path)
    return props


def parse_tiled_shape(objdef):
    if polygondef := objdef.get('polygon'):
        points = []
        for i, pt in enumerate(polygondef):
            # Sometimes Tiled repeats the first point as the last point, and
            # sometimes it does not.  Duplicate points create zero normals,
            # which are REALLY BAD (and turn the player's position into nan),
            # so strip them out
            j = (i + 1) % len(polygondef)
            nextpt = polygondef[j]
            if pt['x'] != nextpt['x'] or pt['y'] != nextpt['y']:
                # FIXME i think we need to preserve the objdef.x/y as the anchor, for some other
                # reason...
                points.append(Vector(pt['x'] + objdef['x'], pt['y'] + objdef['y']))

        if is_polygon_convex(points):
            return [PolygonShape(points)]
        else:
            shapes = []
            for triangle in triangulate(points):
                shapes.append(PolygonShape(triangle))
            return shapes
    elif objdef.get('ellipse'):
        raise ValueError("Tiled ellipses/circles are currently not supported")
        # Tiled stores these by their bounding boxes, which is super weird.
        # Also, only circles are supported.
        #local radius = math.min(objdef.width, objdef.height) / 2
        #return {whammo_shapes.Circle(objdef.x + radius, objdef.y + radius, radius)}
    else:
        # TODO need like, a type, for this.  pygame.Rect?
        return [BoxShape(objdef['x'], objdef['y'], objdef['width'], objdef['height'])]


class TiledBundle:
    def __init__(self, root='', *, autoload_tilesets=True):
        self.root = PurePosixPath(root)
        self.loaded = dict()
        self.spritesets = {}

        if autoload_tilesets:
            for strpath in renpy.list_files():
                path = PurePosixPath(strpath)
                if path.suffix != '.tsj':
                    continue
                try:
                    relpath = path.relative_to(self.root)
                except ValueError:
                    pass
                else:
                    self.load(relpath)

    def load(self, path):
        path = PurePosixPath(posixpath.normpath(path))
        if path in self.loaded:
            return self.loaded[path]

        if path.suffix == '.tmj':
            obj = Map.from_json_file(path=path, bundle=self)
        elif path.suffix == '.tsj':
            obj = Tileset.from_json_file(path=path, bundle=self)
        elif path.suffix == '.png':
            obj = renpy.display.im.Image(str(self.root / path))
        else:
            raise ValueError(f"Don't know how to load path {path!r}")

        self.loaded[path] = obj
        return obj

    def open(self, path, encoding=None):
        return renpy.open_file(str(self.root / path), encoding)


class Map:
    camera_margin_left = 0
    camera_margin_right = 0
    camera_margin_top = 0
    camera_margin_bottom = 0
    player_start = Vector(0, 0)

    def __init__(self, width, height, tilewidth, tileheight, path=None, bundle=None):
        self.width = width
        self.height = height
        self.tilewidth = tilewidth
        self.tileheight = tileheight
        self.path = PurePosixPath(path)
        self.bundle = bundle

        self.layers = []
        self.properties = {}

        # TODO i can't figure out how much of this should be here vs worldscene
        self.actor_templates = []
        self.named_spots = {}
        self.music_zones = {}
        # TODO maybe it should be possible to name arbitrary shapes
        self.named_tracks = {}

    @classmethod
    def from_json_file(cls, path, bundle):
        import json
        with bundle.open(path) as f:
            data = json.load(f)

        return cls.from_json(data, path=path, bundle=bundle)

    @classmethod
    def from_json(cls, data, path=None, bundle=None):
        self = cls(
            data['width'] * data['tilewidth'], data['height'] * data['tileheight'],
            data['tilewidth'], data['tileheight'],
            path=path, bundle=bundle)

        # Copy some basics
        props = extract_properties(data, path)
        default_margin = props.get('camera margin', 0)
        self.camera_margin_left = props.get('camera margin left', default_margin)
        self.camera_margin_right = props.get('camera margin right', default_margin)
        self.camera_margin_top = props.get('camera margin top', default_margin)
        self.camera_margin_bottom = props.get('camera margin bottom', default_margin)
        self.properties = props

        # Load tilesets
        self._tiles_by_gid = {}
        self.tilesets = []
        self.tileset_firstgids = []
        for tilesetdef in data.get('tilesets', ()):
            if source := tilesetdef.get('source'):
                # External tileset; load it
                tileset_path = path.parent / source
                tileset = self.bundle.load(tileset_path)
                if not tileset:
                    tileset = Tileset.from_json_file(tileset_path, self.bundle)
                    bundle.add(tileset_path, tileset)
            else:
                tileset = Tileset.from_json(tilesetdef, self.path, self.bundle)

            self.add_tileset(tileset, tilesetdef['firstgid'])

        # Load layers
        if 'layers' in data:
            self.parse_layers(data['layers'], None)

        return self

    def parse_layers(self, layerdefs, submap):
        for layerdef in layerdefs:
            # Handle group layers
            # FIXME should this actually mean something to the loader?  (note that
            # atm the group layer itself is not actually loaded as a layer)
            # FIXME should store the parent/child relationships too
            # FIXME recurse indefinitely
            if layerdef['type'] == 'group':
                kind = layerdef.get('class') or None
                if kind is not None:
                    # Composite actor, made out of multiple tiles, represented as one or more tile
                    # layers (and an optional extra collision layer).  Currently doesn't have any
                    # behavior, and really is just kind of a big hack for making the y-sorting of large
                    # top-down objects work.
                    layer = Layer.parse_json(layerdef, self)
                    layer.sublayers = []
                    for sublayerdef in layerdef['layers']:
                        layer.sublayers.append(Layer.parse_json(sublayerdef, self))
                    self.add_layer(layer, '')
                else:
                    # Normal group, which is used to make a submap
                    if submap is not None:
                        raise ValueError("Can't nest submaps")
                    inner_submap = layerdef['name']
                    if inner_submap == 'default':
                        inner_submap = ''
                    self.parse_layers(layerdef['layers'], inner_submap)
            else:
                # Top-level layers are just placed on the submap
                self.add_layer(Layer.parse_json(layerdef, self), submap or '')

    def add_tileset(self, tileset, firstgid):
        self.tilesets.append((firstgid, tileset))
        self.tileset_firstgids.append(firstgid)
        # XXX this seems like an unnecessary use of space??
        for relid, tile in tileset.tiles.items():
            self._tiles_by_gid[firstgid + relid] = tile

    def add_layer(self, layer, submap):
        layer.submap = layer.prop('submap') or submap or ''

        self.layers.append(layer)

        # Detach any automatic actor tiles
        # TODO this is largely copy/pasted from below
        # FIXME i think these are deprecated for layers maybe?
        if layer.type == 'tilelayer':
            width = layer.width
            for t, tile in enumerate(layer.tilegrid):
                if not tile or not tile.type:
                    continue

                ty, tx = divmod(t, width)
                # FIXME respect map's tile alignment
                position = Vector(
                    tx * self.tilewidth,
                    (ty + 1) * self.tileheight - tile.tileset.tileheight)
                if tile.anchor:
                    position += tile.anchor
                self.actor_templates.append(
                        ActorTemplate.from_tile(tile, position, layer))

                layer.tilegrid[t] = None
        elif layer.type == 'objectgroup':
            for obj in layer.objects:
                if obj.kind == 'player start':
                    self.player_start = Vector(obj.x, obj.y)
                elif obj.kind == 'spot':
                    self.named_spots[obj.name] = Vector(obj.x, obj.y)
                else:
                    if obj.form == 'tile' and not obj.kind:
                        warnings.warn(
                            f"Found a tile object with no actor?  {obj.tile!r} in {self.path}, layer {layer.name!r}, at ({obj.x}, {obj.y})")
                        continue

                    self.actor_templates.append(ActorTemplate.from_object(obj, layer))
        elif layer.type == 'group' and layer.kind:
            # Group layer that's not a submap; presumably it wants to be an actor
            self.actor_templates.append(ActorTemplate.from_layer(layer))

    def resolve_gid(self, gid):
        if gid == 0:
            return None, None

        tileset_ix = bisect.bisect_right(self.tileset_firstgids, gid) - 1
        firstid, tileset = self.tilesets[tileset_ix]
        return tileset, gid - firstid

    def prop(self, key, default):
        return self.properties.get(key, default)


class ActorTemplate:
    def __init__(self, object_id, key, kind, position, mirror, layer, object, tile):
        self.object_id = object_id
        self.key = key
        self.kind = kind
        self.position = position
        self.mirror = mirror

        self.layer = layer
        self.object = object
        self.tile = tile

    @classmethod
    def from_object(cls, obj, layer):
        return cls(
            object_id=obj.object_id,
            key=obj.name,
            kind=obj.kind,
            position=Vector(obj.x, obj.y),
            mirror=None,
            layer=layer,
            object=obj,
            tile=obj.tile,
        )

    @classmethod
    def from_tile(cls, tile, position, layer):
        return cls(
            object_id=None,
            key=None,
            kind=tile.kind,
            position=position,
            mirror=None,
            layer=layer,
            object=None,
            tile=tile,
        )

    @classmethod
    def from_layer(cls, layer):
        return cls(
            # XXX layers do have IDs, but they have a separate namespace from objects so they
            # might repeat
            object_id=None,
            key=None,
            kind=layer.kind,
            position=layer.offset,
            mirror=None,
            layer=layer,
            object=None,
            tile=None,
        )

    @property
    def collision_shapes(self):
        if self.object:
            return self.object.shapes
        elif self.tile:
            return self.tile.collision_shapes
        else:
            return ()

    def prop(self, key, default=None):
        if self.object:
            return self.object.prop(key, default)
        elif self.tile:
            return self.tile.prop(key, default)
        elif self.layer:
            return self.layer.prop(key, default)
        else:
            return default


class Layer:
    offset = Vector()

    def __init__(self, name, parent_map):
        self.name = name
        self.parent_map = parent_map

        self.type = 'tilelayer'

        self.sublayers = []
        self.objects = []
        self.properties = {}

    @classmethod
    def parse_json(cls, data, parent_map):
        self = cls(data['name'], parent_map)  #, data['width'], data['height'])
        self.kind = data.get('class') or None

        # Mostly for image layers, but does work for tile layers too
        # (Note there are also x/y properties, but they're deprecated)
        self.offset = Vector(data.get('offsetx', 0), data.get('offsety', 0))

        self.type = data['type']
        if self.type == 'tilelayer':
            self.width = data['width']
            self.height = data['height']
        elif self.type == 'imagelayer':
            self.image = parent_map.bundle.load(parent_map.path.parent / data['image'])

        self.objects = []
        for objdef in data.get('objects', ()):
            self.objects.append(MapObject.from_json(objdef, parent_map))

        self.properties = extract_properties(data, parent_map.path)

        if 'data' in data:
            self.tilegrid = {}
            compression = data.get('compression', None)
            encoding = data.get('encoding', 'csv')
            if encoding == 'csv':
                tiledata = data['data']
                #assert isinstance(tiledata, list), type(tiledata)
            elif encoding == 'base64':
                blob = data['data']
                assert isinstance(blob, str)

                import base64
                compressed = base64.b64decode(blob)

                if compression == 'gzip':
                    import gzip
                    packed = gzip.decompress(compressed)
                elif compression == 'zlib':
                    import zlib
                    packed = zlib.decompress(compressed)
                elif compression == 'zstd':
                    raise ValueError("Sorry, but Zstd compression is not currently supported")
                elif compression is None:
                    packed = compressed
                else:
                    raise ValueError(f"Unrecognized compression scheme {compression!r}")

                import itertools
                import struct
                tiledata = list(itertools.chain.from_iterable(struct.iter_unpack('<I', packed)))
            else:
                raise ValueError(f"Unrecognized encoding scheme {encoding!r}")

            self.tiledata = tiledata

        return self

    def prop(self, key, default=None):
        return self.properties.get(key, default)

    def iter_tiles(self):
        if self.type != 'tilelayer':
            return

        tw, th = self.parent_map.tilewidth, self.parent_map.tileheight
        for i, gid in enumerate(self.tiledata):
            if gid == 0:
                continue
            tileset, tile_id = self.parent_map.resolve_gid(gid)
            x = i % self.width
            y = i // self.width
            yield x * tw, y * th, tileset, tile_id


class MapObject:
    tile = None
    mirror = False
    shapes = ()

    def __init__(self, name, form):
        self.name = name
        self.form = form

    @classmethod
    def from_json(cls, data, parent_map):
        if data.get('point', False):
            form = 'point'
        elif 'gid' in data:
            form = 'tile'
        else:
            form = 'shape'

        self = cls(name=data.get('name') or None, form=form)
        self.object_id = data.get('id')
        self.kind = data.get('type', data.get('class')) or None
        self.properties = extract_properties(data, parent_map.path)
        self.x = data['x']
        self.y = data['y']

        if 'gid' in data:
            self.tileset, self.tile_id = parent_map.resolve_gid(data['gid'])
            self.mirror = False
            # Tiled stores these by their bottom left corner, but we want top left thank you
            # XXX i think this may need to check the map's tile positioning?
            self.y -= data['height']

            x = self.x
            y = self.y

            self.tile = self.tileset.tiles.get(self.tile_id)

            if self.tile and self.kind is None and self.tile.kind is not None:
                self.kind = self.tile.kind

            if self.tile and self.tile.anchor:
                self.anchor = self.tile.anchor
                x += self.tile.anchor.x
                y += self.tile.anchor.y
            else:
                self.anchor = Vector()

            self.x = x
            # XXX i think this may need to check the map's tile positioning
            self.y = y
        else:
            self.shapes = parse_tiled_shape(data)

        return self

    def prop(self, key, default=None):
        if key in self.properties:
            return self.properties[key]
        elif self.form == 'tile':
            tile = self.tileset.tiles.get(self.tile_id)
            if tile:
                return tile.prop(key, default)
        return default


class Tileset:
    def __init__(self, path=None, bundle=None):
        self.path = PurePosixPath(path)
        self.bundle = bundle

    @classmethod
    def from_json_file(cls, path, bundle):
        import json
        with bundle.open(path) as f:
            data = json.load(f)

        return cls.from_json(data, path=path, bundle=bundle)

    @classmethod
    def from_json(cls, data, path=None, bundle=None):
        self = cls(path, bundle)

        self.image_width = data['imagewidth']
        self.image_height = data['imageheight']
        self.tile_width = data['tilewidth']
        self.tile_height = data['tileheight']
        self.count = data['tilecount']
        self.columns = data['columns']

        self.image = bundle.load(path.parent / data['image'])

        self.tiles = {}  # dict, not list, because most tiles have no properties
        default_anchors = {}

        for tiledata in data.get('tiles', ()):
            tile_id = tiledata['id']
            self.tiles[tile_id] = Tile(tiledata, self.path, self.bundle)

        for tile_id, tile in self.tiles.items():
            sprite_name = tile.prop('sprite name', None)
            if not sprite_name:
                continue

            args = dict()

            shapes = tile.collision_shapes
            anchor = tile.anchor
            args.source_tile = tile

            # Collect the frames, as a list of quads
            if 'animation' in tile.data:
                frames = []
                durations = []
                for animation_frame in tile.data['animation']:
                    x, y = self.get_tile_position(animation_frame['tileid'])
                    frames.append((x, y, self.tile_width, self.tile_height))
                    durations.append(animation_frame['duration'] / 1000)
                args['frames'] = frames
                args['durations'] = durations

                if tile.prop('animation stops', False):
                    args['loopto'] = None
                elif f := tile.properties.get('animation loops to', None):
                    args['loopto'] = f
            else:
                x, y = self.get_tile_position(tile_id)
                args['frames'] = [(x, y, self.tile_width, self.tile_height)]
                args['durations'] = [1]

            # Other misc properties
            if tile.prop('sprite flipped', False):
                args['mirrored'] = True
            elif tile.prop('sprite doesn\'t flip', False):
                args['symmetrical'] = True

            facing = args['facing'] = tile.prop('facing', 'right')

            # Add the above args as a pose for the sprite name (or names,
            # separated by newlines)
            for full_sprite_name in sprite_name.split("\n"):
                sprite_name, _, pose_name = full_sprite_name.partition('/')
                if sprite_name in self.bundle.spritesets:
                    spriteset = self.bundle.spritesets[sprite_name]
                else:
                    spriteset = SpriteSet(sprite_name, self.image)
                    self.bundle.spritesets[sprite_name] = spriteset

                args['name'] = pose_name

                default_anchors.setdefault(sprite_name, {})

                # FIXME? this is less a sprite property and more an actor property
                if shapes:
                    if len(shapes) > 1:
                        # FIXME
                        warnings.warn(f"{path}: {full_sprite_name!r} has multiple or convex shapes, which aren't yet supported")
                    args['shape'] = shapes[0].clone()

                if anchor:
                    if 'shape' in args:
                        args['shape'].move(-anchor)
                        args['shape'].commit_offset()
                    if facing not in default_anchors[sprite_name]:
                        default_anchors[sprite_name][facing] = anchor
                    args['anchor'] = anchor
                else:
                    args['anchor'] = default_anchors[sprite_name].get(facing, Vector())

                spriteset.add_pose(**args)

        return self

    def get_tile_position(self, tile_id):
        return tile_id % self.columns * self.tile_width, tile_id // self.columns * self.tile_height


class Tile:
    anchor = None
    collision_shapes = ()
    extra_shapes = ()

    def __init__(self, data, path=None, bundle=None):
        self.data = data
        self.kind = data.get('type', None)
        self.properties = {}

        for rawprop in data.get('properties', ()):
            self.properties[rawprop['name']] = rawprop['value']

        if 'objectgroup' in data:
            for obj in data['objectgroup']['objects']:
                objtype = obj.get('class', obj.get('type', None))
                if objtype == 'anchor' or (not objtype and obj.get('point')):
                    # anchor: either typed as 'anchor' or an untyped point
                    self.anchor = Vector(obj['x'], obj['y'])
                elif not objtype or objtype == 'collision':
                    # collision shape
                    new_shapes = parse_tiled_shape(obj)
                    if self.collision_shapes is Tile.collision_shapes:
                        self.collision_shapes = new_shapes
                    else:
                        self.collision_shapes.extend(new_shapes)
                else:
                    # Some unrecognized type
                    # TODO expose these probably; need the type, probably props as well
                    if self.extra_shapes is Tile.extra_shapes:
                        self.extra_shapes = []

                    pass

    def prop(self, key, default=None):
        return self.properties.get(key, default)
