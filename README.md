# zygarde

A little game engine for Ren'Py.

## Disclaimer

This software **is jank as hell** and should not be used **by anyone**.  The main issues with it are:

- When the player saves the game, the _entire map_ ends up in the Ren'Py save file.  This is obviously bananas but it's not clear what should happen instead.

- Everything is drawn via Ren'Py displayables, including individual tiles, so the performance ceiling is...  low.

- The player is currently controlled with arrow keys, which conflicts with Ren'Py's focus moving keys, which forces the map to be modal, which prevents using the quick menu (or any other UI) while the map is active.

- Reloading the map causes it to show at the wrong zoom level and I don't yet know why.

Also, plenty of basic functionality (such as loading zones) simply doesn't exist yet, because I've only been adding features as I have need for them.

## Quickstart

You will need:

* Ren'Py 8.4 or later
* [Tiled](https://www.mapeditor.org/)

If you haven't yet, create a new Ren'Py project however you like.

### Install zygarde

Copy the `zygarde` directory and its contents into your `game/libs/` directory.  (Everything else is documentation and examples, which you don't need.)

### Create a player

Make a `game/tiled/` directory in your Ren'Py project to store the sprites and maps in.  (You can call it whatever you want, and organize it however you want.)

Draw a player spritesheet.  This is left as an exercise to the reader.  Save it in your Tiled directory.

Open Tiled and create a new tileset for the player spritesheet.  Save it in your Tiled directory.  **Be sure to save it as JSON!**  Tiled should offer `.tsj` as the file extension.

Click on the top-left player sprite.  To set it up for use with zygarde:

- Find the Properties dialogue and click the + button in the bottom left.  Choose `string` as the type, and name it `sprite name`.  Click OK, then enter `player/stand` as the value.  Here, `player` is the name of the sprite, and `stand` is the name of the pose it's in.

- Add a `string` property called `facing`, and set it to the direction the sprite is looking: `left`, `right`, `up`, or `down`.

- Open the collision editor.  (Either use the toolbar button that looks like a blue rectangle and circle overlapping; select View &gt; Views and Toolbars &gt; Tile Collision Editor in the menu; or press <kbd>ctrl-shift-o</kbd>.)  In the panel that opens, choose Insert Point (from the panel's toolbar — it's the upside-down raindrop — or press <kbd>i</kbd>), and place a point on the sprite, generally at a position that looks like it's between the bottom of a character's feet, or otherwise at their bottom center.

    The new point should be selected, and the Properties panel should now be showing its properties.  In that panel, set the Class to `anchor`.

    This is the sprite's _anchor_.  The player's position is a single point, and when zygarde needs to draw the player, the sprite is aligned so that its anchor is at that point.  If you want to move it around, you can use the Select Objects tool (<kbd>S</kbd>).

- Still in the collision editor, switch to the Insert Rectangle tool and draw a rectangle to mark the sprite's hitbox.  It should probably be centered on the anchor.

Repeat this process to define the player's other facing directions.  You do need to define anchors for each facing, but you _should not_ draw a new collision shape — it'll be automatically inherited from the first sprite.  (The collision shape will automatically move to match the anchor.)

Repeat this process again for walk animations, except name the sprite `player/walk` this time.  (You almost certainly shouldn't need to define new anchors here.)  To animate a sprite, open the animation editor via the toolbar button that looks like a film projector.

**Tip:** The Properties panel supports copy/pasting properties between tiles.

**Tip 2:** Points and shapes are subject to snapping.  Tiled has several levels of snapping, which you can switch between under View &gt; Snapping.  You can also adjust the "fine grid" in the Preferences dialog.


### Create a map

Draw some world tiles, and save them in your Tiled directory.  This is, again, left as an exercise to the reader.

In Tiled, create another new tileset for your world tiles.  Save it in your Tiled directory.  You don't need to do anything else with it yet.

Create a map, with the same tile size as your tileset.  (The map size can be whatever you want.)  Draw a bunch of tiles.

In the Layers panel, rename the layer to `background`.  (zygarde uses the name of the layer for ordering, by default.)

Now add a new object layer, and switch to the Insert Point tool.  Place a point somewhere, and now in the Properties panel, set its Class to `player start`.

Save the map to your Tiled directory.  Again, **save it as JSON!**  The file extension should be `.tmj`.


### Plug it into Ren'Py

In your Ren'Py script, _before_ the script starts, do this:

    default zygame = zygarde.Game(root='tiled/', player_sprite_name='player', player_speed=96)

(**DO NOT** use `define`!  Only use `define` for constant values.)

Set these values as appropriate.

Then, somewhere in your script (i.e., after `label start:`), when you want to _show_ the game (likely in the background, early on):

    $ zygame.change_map('map.tmj')
    show expression zygarde.Renderer(zygame):
        nearest True
        xalign 0.5
        yalign 0.5
        xsize 1.0
        ysize 1.0
        zoom 1

You can scale the map by changing these ATL properties — for example, to scale it up to 2×, set the `size` properties to 0.5 and the `zoom` to 2.

When you want the player to be able to _control_ the game:

    $ zygame.run()


### Add a little guy

Set up an NPC in the same way as the player, but with a different sprite name.  (You don't need a walk animation.)

In Tiled, in your map, select the object layer, then switch to the Insert Tile tool (the picture button in the toolbar, or <kbd>t</kbd>).  Select your NPC sprite in the Tilesets panel, then click somewhere to place it.

In the Properties panel:

- Set the Class to `zygarde jump`.

- Add a new `string` property called `label`, and call it whatever you want.

Now you can create a Ren'Py label of the same name, and when you interact with the NPC (via <kbd>spacebar</kbd>), Ren'Py will jump to that label.  If you want to later return control to the game, just call `zygame.run()` again.

And that's basically it!


## "Documentation"

### Tilesets

A tile becomes a zygarde-compatible sprite once given a `sprite name` property.  You can animate a sprite by giving its tile a regular Tiled animation; it'll play automatically within Ren'Py.

Sprites have a `facing`, the direction the sprite is looking in.  Up to eight are supported: `up`, `down`, `left`, and `right` for the four usual directions, plus `up_left`, `up_right`, `down_left`, and `down_right`.  All of them are optional; zygarde will use the nearest available facing, including horizontally mirroring to turn e.g. `left` into `right` when possible.  The default facing is `right`, and that's all you need for a functional character.

A sprite's anchor can be defined by placing a point with the `anchor` class on its tile.  Its collision shape can be defined by simply drawing a shape on its tile.

Circles/ellipses, or multiple shapes for a single tile, are currently not supported.  Collision shapes for _tiles_ must also be convex.  (That means if you wrapped a string around the shape and pulled it taught, there wouldn't be any gaps between the string and the shape.  A square is convex; a heart is not.)

Sprites can also take the following properties.  They only need to go on the tile with the `sprite name` property, not on tiles used as animation frames.

- `animation stops` (boolean): If true, the animation will only play once, then stop.

- `animation loops to` (integer): Index of the frame to loop to.  For example, if an animation has four frames, and this property is set to 2, then the sprite will animate as 0 1 2 3 2 3 2 3...

- `sprite doesn't flip` (boolean): If true, whenever this sprite is used to fill another facing (e.g. turning a `left` into a `right`), it won't be mirrored.  This is occasionally useful for effects where a character still counts as facing left or right, but the actual artwork is facing up or down.

- `sprite flipped` (boolean): If true, this sprite will be horizontally mirrored when it's drawn.  This is only really useful in a very specific circumstance: you have an asymmetrical character, so you need separate `left` and `right` artwork, and both are facing the same direction because it makes things easier on the artist.  But that's happened to me several times, so here you go.

----

A tile can also be given a Tiled class, in which case, any time it appears in a map, it will turn into an actor of that name.  (This is how the player setup above works.)  This works both for tiles on tile layers, and for tile objects on tile layers.


### The map

Layers can have the following properties:

- `z`, which gives...  z-ordering.  For top-down RPG-style maps, most things are sorted by their y-coordinate, but the z-order is useful for things like the floor and ceiling tiles.

Image layers are also supported.  In fact, a map doesn't need to have any tile layers at all.  You can just draw a whole map by hand, add it as an image layer, and draw your own collision shapes (using the `collision` type below).


### Built-in actor types

#### `collision`

An invisible, solid area.

This should _not_ be used on tiles.  Instead, draw a shape directly on the map, on an object layer — either a rectangle or a polygon, _not_ a circle or ellipse — and set its Class to `collision`.

Unlike tiles, a collision shape doesn't have to be concave.

Properties:

- `interact passthru` (boolean): If true, this shape will be ignored when the player presses spacebar to try to interact with something.  (The default behavior is to try to interact with the nearest solid object, which prevents e.g. striking up conversation through a wall.)

#### `zygarde jump`

An object that, when interacted with, causes Ren'Py to jump to a label.

This can be used on a tile _or_ on a shape, in which case the interactable area is simply invisible (but still solid).

Properties:

- `label` (string, **required**): The label to jump to.

- `z` (number): An explicit z-ordering, just like for layers.

- `altitude` (number): Distance above the ground.  Useful for objects that are floating, on top of furniture, or otherwise off the ground.  (This is added to the y-position when sorting objects for drawing.)

#### `zygarde quilt`

A way to add depth to a hand-drawn map with minimal fuss.  If you have a map with a bunch of furniture or trees or other big objects, and you want the player to be able to walk behind them, the quilt is for you.

This should _not_ be used on tiles.  The setup is a little specific:

1. Create a layer _group_, and set its class to `zygarde quilt`.

2. Add an image layer to the group.  Set it to the image, as you might imagine.

3. Add an object layer to the group.  For each large object you want to define, draw a rectangle, then place a point within it to define its anchor (generally its bottom middle).

Now the objects should draw above or below your player the way you expect.

Note that the quilt does _not_ handle collision or interaction.  You have to do that yourself on another object layer (_outside_ of the group), where you can define `collision` and `zygarde jump` objects as you please.


### Python API

The `zygame` object is an instance of `zygarde.Game`.  The player is a `zygarde.Player`, a subclass of `zygarde.Actor`.  There's also a `zygarde.Vector` type that's used frequently, e.g. for actor positions.  Reading the source code may be useful.

Actors can be identified by their Tiled name, which in zygarde becomes their "key".  Named actors can be found in `Game.actors_by_key`, so you can manipulate a named actor from Python after loading the map.

----

`Actor` has the following attributes and methods that you may find useful:

- `transform` — An arbitrary Ren'Py `Transform` that will be used when drawing the actor.  You can use this to change an actor's opacity, recolor it, or even apply arbitrary shaders.

- `z` and `altitude` — As described previously.

- `facing` — The actor's facing.  Do **NOT** set this by hand; use the following method instead.

- `set_facing(facing: str)` — Change the actor's facing.

- `pos` — The actor's position, as a `Vector`.  Strictly speaking, this is optional, but most actors have one.  You should **NOT** set this manually, or collision detection might get confused; use the two following methods instead.

- `move(delta: Vector)` — Move the actor by some amount.

- `move_to(point: Vector)` — Move the actor to a particular position.

----

`Game` has the following attributes and methods that you may find useful:

- `change_map(map_path: str)` — Change the map.  The player will be moved to the new map's player start point.

- `add_actor(actor: Actor)` — Add an actor to the map.

- `remove_actor(actor: Actor)` — Remove an actor from the map.

- `remove_actor_by_key(key: str)` — Remove an actor from the map, by its key.  This returns the removed actor.

Probably most of this should be on a separate `Map` type, but that doesn't exist yet.


### Creating new actors

This is a thing you can do, from an `init python` block.  Probably check the source code and do something similar.

You can create actors in Python code and add them to the map manually, or you can give your type a name and define a `from_template` classmethod.

The main important thing is to define `get_displayable()` and return a tuple of a Ren'Py displayable, its x position, and its y position.
