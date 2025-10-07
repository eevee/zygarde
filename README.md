# zygarde

A little game engine for Ren'Py.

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

- Find the Properties dialogue and click the + button in the bottom left.  Choose `string` as the type, and name it `sprite name`.  Click OK, then enter `player/stand` as the value.  Here, `player` is the name of the sprite, and `stand` is the pose it's in.

- Add a `string` property called `facing`, and set it to the direction the sprite is looking: `left`, `right`, `up`, or `down`.

- Open the collision editor.  (Either use the toolbar button that looks like a blue rectangle and circle overlapping; select View &gt; Views and Toolbars &gt; Tile Collision Editor in the menu; or press <kbd>ctrl-shift-o</kbd>.)  In the panel that opens, choose Insert Point (from the panel's toolbar — it's the upside-down raindrop — or press <kbd>i</kbd>), and place a point on the sprite, generally at a position that looks like it's between the bottom of a character's feet, or otherwise at their bottom center.

    The new point should be selected, and the Properties panel should now be showing its properties.  In that panel, set the Class to `anchor`.

    This is the sprite's _anchor_ — whenever zygarde needs to draw the sprite at a point, it'll align the sprite so that the anchor is positioned at that point.  If you want to move it around, you can use the Select Objects tool (<kbd>S</kbd>).

- Still in the collision editor, switch to the Insert Rectangle tool and draw a rectangle to mark the sprite's hitbox.  It should probably be centered on the anchor.

Repeat this process to define the player's other facing directions.  You do need to define anchors for each facing, but you _should not_ draw a new collision shape — it'll be automatically inherited from the first sprite.  (The collision shape will automatically move to match the anchor.)

Repeat this process again for walk animations, except name the sprite `player/walk` this time.  (You almost certainly shouldn't need to define new anchors here.)  To animate a sprite, open the animation editor via the toolbar button that looks like a film projector.

**Tip:** The Properties panel supports copy/pasting properties between tiles.


### Create a map

Draw some world tiles, and save them in your Tiled directory.  This is, again, left as an exercise to the reader.

In Tiled, create another new tileset for your world tiles.  Save it in your Tiled directory.  You don't need to do anything else with it yet.

Create a map, with the same tile grid as your world tiles.  (The map size doesn't matter.)  Draw a bunch of tiles.

In the Layers panel, rename the layer to `background`.  (zygarde uses the name of the layer for ordering.)

Now add a new object layer, and switch to the Insert Point tool.  Place a point somewhere, and now in the Properties panel, set its Class to `player start`.

Save the map to your Tiled directory.  Again, **save it as JSON!**  The file extension should be `.tmj`.


### Plug it into Ren'Py

In your Ren'Py script, _before_ the script starts, do this:

    default zygame = zygarde.Game(root='tiled/', player_sprite_name='player', player_speed=96)

(**DO NOT** use `define`!  Only use `define` for constant values.)

Set these values as appropriate.

Then, somewhere in your script, when you want to _show_ the game (likely in the background, early
on):

    $ zygame.change_map('manilla.tmj')
    show expression zygarde.Renderer(zygame):
        nearest True
        xsize 1.0
        ysize 1.0
        zoom 1

And when you want the player to be able to _control_ the game:

    call zygarde_advance(zygame)

And that's pretty much it?


### Add a little guy

Set up an NPC in the same way as the player, but with a different sprite name.  (You don't need a walk animation.)

In Tiled, in your map, select the object layer, then switch to the Insert Tile tool (the picture button in the toolbar, or <kbd>t</kbd>).  Select your NPC sprite in the Tilesets panel, then click somewhere to place it.

In the Properties panel:

- Set the Class to `renpy label`.

- Add a new `string` property called `label`, and call it whatever you want.

Now you can create a Ren'Py label of the same name, and when you interact with the NPC (via <kbd>spacebar</kbd>), Ren'Py will jump to that label.
