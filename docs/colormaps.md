---
render_macros: true
---

# Colormaps

The [`cmap.Colormap`][cmap.Colormap] type represents a colormap.

Also known as a LUT (look-up table), a colormap is a mapping from a scalar value
to a color.  Colormaps are used in a variety of contexts, including image
processing, data visualization, and scientific visualization.  The `cmap`
library provides a [number of built-in colormaps](catalog/index.md), including
all of the colormaps in matplotlib, cmocean, colorbrewer, colorcet, crameri, and
more.

```python
from cmap import Colormap

# argument can be any "ColormapLike".  See rules below
cm = Colormap("viridis")
```

## `ColormapLike` objects

The following objects can be interpreted as a colormap, and used as the first argument
to the [`cmap.Colormap`][] constructor; `cmap` refers to these objects collectively as
["`ColormapLike`"][cmap.ColormapLike].  Briefly, valid arguments are of type:

- [`str`](#str)
- [`Iterable[ColorLike | tuple[float, ColorLike]]`](#iterablecolorlike-tuple)  *(see [`ColorLike`](colors.md#colorlike-objects))*
- [`numpy.ndarray`](#numpyndarray)
- [`dict`](#dict)
- [`Callable[[ArrayLike], ArrayLike]`](#callable)

### `str`

- A `string` containing a [recognized colormap name](catalog/index.md).

    - `Colormap('viridis')` {{ cmap_expr("'viridis'") }}
    - `Colormap('batlow')` {{ cmap_expr("'batlow'") }}

    !!!note "Matplotlib names"
        Any valid matplotlib colormap key that could be used in `matplotlib.colormaps[...]`
        is also a valid `cmap` colormap name.

- A string containing a [recognized colormap name](catalog/index.md) suffixed with `"_r"`
   to reverse the colormap:

    - `Colormap('viridis_r')` {{ cmap_expr("'viridis_r'") }}
    - `Colormap('batlow_r')` {{ cmap_expr("'batlow_r'") }}

### `Iterable[ColorLike | tuple]`

- An [`Iterable`][typing.Iterable] of [`ColorLike`](colors.md#colorlike-objects) objects:

    - `Colormap(['blue', 'yellow', 'red'])` {{ cmap_expr("['blue', 'yellow', 'red']") }}
    - `Colormap([(0, 0, 1.), "#FF0", "rgb(255, 0, 0)"])` {{ cmap_expr('[(0, 0, 1.), "#FF0", "rgb(255, 0, 0)"]') }}

    !!!note
        In the case of an iterable of colors, all colors are assumed to be
        equally spaced along the colormap.

- An [`Iterable`][typing.Iterable] of `ColorLike` OR `tuple[float,
   ColorLike]` objects, where the `float` represents the position of the color
   along the colormap from 0-1 (*aka* the "color stop"):

    - `Colormap([(0, 'blue'), (0.8, 'yellow'), (1, 'red')])` {{ cmap_expr("[(0, 'blue'), (0.8, 'yellow'), (1, 'red')]") }}

    If omitted, the first and last color stops are assumed to be at 0 and 1,
    respectively.

    - `Colormap(['blue', (0.8, 'yellow'), 'red'])` {{ cmap_expr("['blue', (0.8, 'yellow'), 'red']") }}

    If the first or last color stop is *not* at 0 or 1, the first/last color is
    repeated at the 0th or 1 position, respectively.

    - `Colormap([(0.4, 'blue'), (0.8, 'yellow'), 'red'])` {{ cmap_expr("[(0.4, 'blue'), (0.8, 'yellow'), 'red']") }}

         *(same as `['blue', (0.4, 'blue'), (0.8, 'yellow'), 'red']`)*

    If internal stops are *partially* provided, the missing values are
    assumed to be equally spaced between any provided neighboring positions
    (or 0 and 1, if none are provided).  They are **NOT** placed at their global
    `index / (len(colors) - 1)`.

    - `Colormap(['blue', 'green', (0.8, 'yellow'), 'red'])` {{ cmap_expr("['blue', 'green', (0.8, 'yellow'), 'red']") }}

        *(same as `['blue', (0.4, 'green'), (0.8, 'yellow'), 'red']`)*

    A single color yields a constant colormap that returns that color for every
    value of `x` (i.e. `f(x) = c`).  Any explicit stop position on the single
    color is ignored, since position is meaningless for a constant mapping.

    - `Colormap(['violet'])` {{ cmap_expr("['violet']") }}

### `numpy.ndarray`

A [`numpy.ndarray`][], in one of the following formats:

- an **`(N, 3)`** array of `N` RGB colors equally spaced along the colormap:

    `Colormap(np.array([[0, 0, 1.], [1., 1., 0], [1., 0, 0]]))` {{ cmap_expr("np.array([[0, 0, 1.], [1., 1., 0], [1., 0, 0]])") }}

- an **`(N, 4)`** array of `N` RGBA colors equally spaced along the colormap:

    `Colormap(np.array([[0, 0, 1., 1.], [1., 1., 0, 0.7], [1., 0, 0, 0.3]]))` {{ cmap_expr("np.array([[0, 0, 1., 1.], [1., 1., 0, 0.7], [1., 0, 0, 0.3]])") }}

- an **`(N, 5)`** array of color stops, where the first column is the position of the color stop
    and the remaining 4 columns are the RGBA colors:

    <!-- fmt: off -->
    ```python
    Colormap(np.array([
        # pos, r,   g,   b,   a
        [0.0, 0.0, 0.0, 1.0, 1.0],
        [0.8, 1.0, 1.0, 0.0, 1.0],
        [1.0, 1.0, 0.0, 0.0, 1.0],
    ]))
    ```
    <!-- fmt: on -->

    {{ cmap_expr("np.array([[0, 0, 0, 1., 1.], [0.8, 1., 1., 0, 1.], [1., 1., 0, 0, 1.]])") }}

### `dict`

- A `{position -> color}` `dict` of color stops, where the keys are the positions of the color stops
   and the values are the colors:

    - `Colormap({0: 'blue', 0.5: 'yellow', 1: 'red'})` {{ cmap_expr("{0: 'blue', 0.5: 'yellow', 1: 'red'}") }}

- A [matplotlib-style `segmentdata`
   dict](https://matplotlib.org/stable/tutorials/colors/colormap-manipulation.html#creating-linear-segmented-colormaps),
   with keys `"red"`, `"green"`, `"blue"`, and (optionally) `"alpha"` and values that are
   either:

    - an (N, 3) array-like `[[x, y0, y1], ...]` where `x` is the color stop position,
      and `y0` and `y1` are the values of the color on either side of the stop
      position.

        <!-- fmt: off -->
        ```python
        cdict = {
            #         x     y0   y1
            "red":   [[0.0,  0.0, 0.0],
                      [0.5,  1.0, 1.0],
                      [1.0,  1.0, 1.0]],
            "green": [[0.0,  0.0, 0.0],
                      [0.25, 0.0, 0.0],
                      [0.75, 1.0, 1.0],
                      [1.0,  1.0, 1.0]],
            "blue":  [[0.0,  0.0, 0.0],
                      [0.5,  0.0, 0.0],
                      [1.0,  1.0, 1.0]],
        }
        Colormap(cdict)
        ```
        <!-- fmt: on -->

        {{ cmap_expr("{'red': [[0,0,0],[0.5,1.,1.],[1.,1.,1.]], 'green': [[0,0,0],[0.25,0,0],[0.75,1.,1.],[1.,1.,1.]], 'blue': [[0,0,0],[0.5,0,0],[1.,1.,1.]]}") }}

    - a callable that accepts an array of 0-1 values and returns another array of 0-1 values:

        `Colormap({"red": lambda x: x, "green": lambda x: x**2, "blue": lambda x: x**0.5})`
        {{ cmap_expr('{"red": lambda x: x, "green": lambda x: x**2, "blue": lambda x: x**0.5}') }}

### `Callable`

- A single [`Callable`][typing.Callable], object which must accept an array of
  values and return an `(N, 3)` or `(N, 4)` array of colors
    - `Colormap(lambda x: np.stack([x, np.sin(x*10), np.cos(x*10)], axis=1))`
      {{ cmap_expr("lambda x: np.stack([x, np.sin(x*10), np.cos(x*10)], axis=1)") }}

## Usage

### Mapping data to colors

Call a colormap with an array of values to get an array of RGBA colors, with
shape `data.shape + (4,)`. Float values are expected to be normalized to
[0, 1]:

```python
import numpy as np
from cmap import Colormap

cm = Colormap("viridis")
data = np.random.random((64, 64))

cm(data)  # float RGBA array, shape (64, 64, 4)
cm(data, bytes=True)  # uint8 RGBA array, shape (64, 64, 4)
cm(0.5)  # a single Color
```

Values below 0, above 1, and NaN use the colormap's `under`, `over`, and
`bad` colors. By default these are the first color, the last color, and
transparent:

```python
cm = Colormap("viridis", under="black", over="white", bad="gray")
cm([-0.1, 0.5, 1.2, np.nan], bytes=True)
# array([[  0,   0,   0, 255],
#        [ 32, 144, 140, 255],
#        [255, 255, 255, 255],
#        [128, 128, 128, 255]], dtype=uint8)
```

Integer arrays are used as indices directly into the colormap's lookup table
(LUT). See [`Colormap.__call__`][cmap.Colormap.__call__] for details.

### Using qualitative colormaps

Consider a ColorBrewer qualitative colormap from the default catalog with eight color stops

```python
c = Colormap("colorbrewer:set1_8")
c.color_stops
```

As with all colormaps, the color stop positions are in [0, 1]

```python
ColorStops(
    (0.0, Color((0.8941, 0.102, 0.1098))),
    (0.14285714285714285, Color((0.2157, 0.4941, 0.7216))),
    (0.2857142857142857, Color((0.302, 0.6863, 0.2902))),
    (0.42857142857142855, Color((0.5961, 0.3059, 0.6392))),
    (0.5714285714285714, Color((1.0, 0.498, 0.0))),
    (0.7142857142857142, Color((1.0, 1.0, 0.2))),
    (0.8571428571428571, Color((0.651, 0.3373, 0.1569))),
    (1.0, Color((0.9686, 0.5059, 0.749))),
)
```

so a floating point value in [0, 1] can be used to map to a color

```python
c(0.2)
```

which will use nearest neighbor interpolation by default to return the second color exactly

```python
Color((0.2157, 0.4941, 0.7216))
```

even though the position is in between the second and third color stops.

However, qualitative colormaps are often used to map integer valued or categorical values to colors.
The behavior of calling a `Colormap` depends on the type of the input.
Calling a `Colormap` with an integer

```python
c(1)
```

indexes directly into the colormap's LUT

```python
Color((0.2157, 0.4941, 0.7216))
```

which is often a more natural operation.

#### Cycling through colors

When using qualitative colormaps to map integer values, sometimes the input domain
may be larger than the number of colors in the colormap.

By default, values less than zero

```python
c(-1)
```

map to the first color

```python
Color((0.8941, 0.102, 0.1098))
```

and values greater than the number of colors

```python
c(9)
```

map to the last color

```python
Color((0.9686, 0.5059, 0.749))
```

This behavior can be customized by providing the `under` and `over` colors when initializing a `Colormap`.
Instead, sometimes it is preferable for the mapping to cycle through the color stops.

There is currently no built-in way to do this when calling the `Colormap`, but it can be done by using the
modulo operator on the input value with `Colormap.num_colors`

```python
c(9 % c.num_colors)
```

which now maps to the first color


```python
Color((0.8941, 0.102, 0.1098))
```

This also works well when using an array as input

```python
c(np.arange(16) % c.num_colors)
```

which returns the cycled RGBA color values in an array output

<!-- fmt: off -->
```python
array([[0.89411765, 0.10196078, 0.10980392, 1.        ],
       [0.21568627, 0.49411765, 0.72156863, 1.        ],
       [0.30196078, 0.68627451, 0.29019608, 1.        ],
       [0.59607843, 0.30588235, 0.63921569, 1.        ],
       [1.        , 0.49803922, 0.        , 1.        ],
       [1.        , 1.        , 0.2       , 1.        ],
       [0.65098039, 0.3372549 , 0.15686275, 1.        ],
       [0.96862745, 0.50588235, 0.74901961, 1.        ],
       [0.89411765, 0.10196078, 0.10980392, 1.        ],
       [0.21568627, 0.49411765, 0.72156863, 1.        ],
       [0.30196078, 0.68627451, 0.29019608, 1.        ],
       [0.59607843, 0.30588235, 0.63921569, 1.        ],
       [1.        , 0.49803922, 0.        , 1.        ],
       [1.        , 1.        , 0.2       , 1.        ],
       [0.65098039, 0.3372549 , 0.15686275, 1.        ],
       [0.96862745, 0.50588235, 0.74901961, 1.        ]])
```
<!-- fmt: on -->

The behavior of calling a `Colormap` with an array depends on its `dtype`.
With a floating point `dtype`, it expects the values to be [0, 1], so the
equivalent call to the above is

```python
c(np.linspace(0, 2, 16, endpoint=False) % 1)
```

which returns the same output array values.


## Immutability

All colormaps are immutable and cannot be modified after instantiation.

## Usage with external visualization libraries

A primary motivation of `cmap` is to make it easy to use colormaps in
external visualization libraries.  To that end, `cmap.Colormap` provides
`to_<libname>()` methods for a number of libraries:

!!!tip
    Some of these methods take additional arguments, see [Colormap API][cmap.Colormap]
    for details.

- [matplotlib](https://matplotlib.org/)

    ```python
    Colormap("viridis").to_mpl()  # or to_matplotlib()
    ```

    Returns an instance of `matplotlib.colors.Colormap`.

- [napari](https://napari.org/)

    ```python
    Colormap("viridis").to_napari()
    ```

    Returns an instance of `napari.utils.colormaps.colormap.Colormap`.

- [vispy](https://vispy.org/)

    ```python
    Colormap("viridis").to_vispy()
    ```

    Returns an instance of `vispy.color.colormap.Colormap`.

- [pygfx](https://pygfx.readthedocs.io/en/latest/)

    ```python
    Colormap("viridis").to_pygfx()
    ```

    Returns an instance of `pygfx.TextureMap`.

- [plotly](https://plotly.com/python/)

    ```python
    Colormap("viridis").to_plotly()
    ```

    Returns a list of tuples, where each tuple is a color stop:

    ```python
    [
        [0.0, 'rgb(68, 1, 84)'],
        [0.00392156862745098, 'rgb(68, 2, 86)'],
        [0.00784313725490196, 'rgb(69, 4, 87)'],
        [0.011764705882352941, 'rgb(69, 5, 89)'],
        ...
    ```

- [bokeh](https://docs.bokeh.org/en/latest/)

    ```python
    Colormap("viridis").to_bokeh()
    ```

    Returns an instance of `bokeh.models.mappers.LinearColorMapper`

- [altair](https://altair-viz.github.io/)

    ```python
    Colormap("viridis").to_altair()
    ```

    Returns a list of hexadecimal color strings.

- [gee](https://developers.google.com/earth-engine/guides/quickstart_python)

    ```python
    Colormap("viridis").to_gee()
    ```
    Returns a list of hexadecimal color strings (without a `#` prefix).

- [pyqtgraph](https://pyqtgraph.org/)

    ```python
    Colormap("viridis").to_pyqtgraph()
    ```

    Returns an instance of
    [`pyqtgraph.ColorMap`](https://pyqtgraph.readthedocs.io/en/latest/api_reference/colormap.html#pyqtgraph.ColorMap)

### Using cmap with Plotnine

[Plotnine](https://plotnine.org/) accepts lists of hex colors.  For a continuous
variable such as engine displacement, sample a sequential colormap at evenly
spaced positions.  [`scale_color_gradientn`](https://plotnine.org/reference/scale_color_gradientn.html)
interpolates between the samples.

```python
import plotnine as p9
from plotnine.data import mpg
from cmap import Colormap

base = p9.ggplot(mpg, p9.aes("cty", "hwy"))
gradient = [c.hex for c in Colormap("crameri:batlow").iter_colors(256)]
(
    base
    + p9.geom_point(p9.aes(color="displ"))
    + p9.scale_color_gradientn(colors=gradient)
).show()
```

For categories, give [`scale_color_manual`](https://plotnine.org/reference/scale_color_manual.html)
one color per category.  Calling `iter_colors()` without an argument preserves
all seven colors in `tol:bright`, one for each vehicle class in `mpg`.

```python
palette = [c.hex for c in Colormap("tol:bright").iter_colors()]
(
    base
    + p9.geom_point(p9.aes(color="class"))
    + p9.scale_color_manual(values=palette)
).show()
```

### Using cmap names as matplotlib strings

`cmap` does not register its colormaps with matplotlib on import.  To use catalog
names as plain strings anywhere matplotlib accepts a colormap name, call [`cmap.register_mpl`][]:

```python
import cmap
import matplotlib.pyplot as plt

cmap.register_mpl("tol:*", "batlow")  # names or fnmatch patterns
plt.imshow(data, cmap="tol:sunset")
plt.imshow(data, cmap="crameri:batlow_r")  # reversed versions are registered too
```

Colormaps are registered under their canonical, fully-qualified name (lowercase, with
`_` in place of `-` or spaces: `Colormap(name).name`), so they never collide with
matplotlib's builtin names.

!!!note "For library authors"
    Please don't call `cmap.register_mpl("*")` on behalf of your users: it adds
    1300+ entries to matplotlib's global registry, visible to all code in the
    session, and takes a second or more.  Prefer registering the specific name(s)
    you need.

## Usage with pydantic

`Colormap` can be used as a field type in [pydantic](https://docs.pydantic.dev/)
models. Fields accept any [`ColormapLike`](#colormaplike-objects) value.
Colormaps from the catalog serialize to their name, and other colormaps
serialize to the output of [`Colormap.as_dict`][cmap.Colormap.as_dict]. Either
way, the result validates back to an equal colormap.

```python
from pydantic import BaseModel
from cmap import Colormap


class Foo(BaseModel):
    colormap: Colormap


Foo(colormap="viridis").model_dump_json()
# '{"colormap":"bids:viridis"}'

Foo(colormap=["red", "green"]).model_dump_json()
# '{"colormap":{"name":"custom colormap","identifier":"custom_colormap",
#   "category":null,"value":[[0.0,[1.0,0.0,0.0,1]],[1.0,[0.0,0.5019607843137255,0.0,1]]]}}'
```

This also works in
[`psygnal.EventedModel`](https://psygnal.readthedocs.io/en/latest/API/model/).

??? note "pydantic v1"
    With pydantic v1, `Colormap` fields validate the same way, but serializing
    to JSON requires an encoder:

    ```python
    class Foo(BaseModel):
        colormap: Colormap

        class Config:
            json_encoders = {Colormap: Colormap.as_dict}
    ```

## Rich repr

If you use [`rich` pretty
printing](https://rich.readthedocs.io/en/stable/reference/pretty.html#rich.pretty.install),
`Colormap` objects have a nice repr that shows the color in the terminal

```python
from rich import pretty

pretty.install()
```

![rich repr](images/colormap_repr.png)
