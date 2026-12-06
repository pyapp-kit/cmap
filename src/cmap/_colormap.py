"""Colormap object."""

from __future__ import annotations

import base64
import itertools
import warnings
from collections.abc import Callable, Iterable, Sequence
from copy import copy
from functools import partial
from numbers import Number
from typing import TYPE_CHECKING, Any, NamedTuple, Union, cast, overload

import numpy as np
import numpy.typing as npt

from . import _external
from ._catalog import Catalog
from ._color import Color, ColorLike

if TYPE_CHECKING:
    from collections.abc import Iterator
    from typing import Literal, NotRequired, TypeAlias, TypeGuard

    import bokeh.models
    import matplotlib.colors
    import matplotlib.figure
    import napari.utils.colormaps
    import pygfx
    import pyqtgraph
    import vispy.color
    from numpy.typing import ArrayLike, NDArray
    from pydantic import GetCoreSchemaHandler
    from pydantic_core import CoreSchema
    from typing_extensions import TypedDict

    from ._catalog import CatalogItem

    LutCacheKey = tuple[int, float, bool]
    RGBABytes = tuple[np.uint8, np.uint8, np.uint8, np.uint8]
    Interpolation = Literal["linear", "nearest"]

    class MPLSegmentData(TypedDict, total=False):
        red: list[tuple[float, float, float]] | Callable[[np.ndarray], np.ndarray]
        green: list[tuple[float, float, float]] | Callable[[np.ndarray], np.ndarray]
        blue: list[tuple[float, float, float]] | Callable[[np.ndarray], np.ndarray]
        alpha: list[tuple[float, float, float]] | Callable[[np.ndarray], np.ndarray]

    class ColormapDict(TypedDict):
        name: str
        identifier: str
        category: str | None
        value: list[tuple[float, list[float]]]
        # written only when they hold non-default state, so a colormap that has none
        # of them serializes exactly as it did before they existed
        interpolation: NotRequired[Interpolation]
        under: NotRequired[list[float]]
        over: NotRequired[list[float]]
        bad: NotRequired[list[float]]
        neg_inf: NotRequired[list[float]]
        pos_inf: NotRequired[list[float]]
        nan: NotRequired[list[float]]


# the extreme colors, in constructor-argument spelling; `<field>_color` is the property.
# `as_dict()` and pickle iterate this; `reversed()`, `shifted()` and `with_extremes()`
# spell out each one, so a new extreme must be added there too.
_EXTREME_FIELDS = ("under", "over", "bad", "neg_inf", "pos_inf", "nan")

LutCallable: TypeAlias = Callable[["NDArray"], "NDArray"]
"""Function type for a callable that takes an array of values in the range [0, 1] and returns an (N, 4) array of RGBA values in the range [0, 1]."""  # noqa

ColorStopLike: TypeAlias = Union[tuple[float, ColorLike], "NDArray"]
"""A single color-stop: 2-tuple of a scalar "stop" value and a color-like object, or an array of color-like objects."""  # noqa

# All of the things that we can pass to the constructor of Colormap
ColormapLike: TypeAlias = Union[
    str,  # colormap name, w/ optional "_r" suffix
    Iterable[ColorLike | ColorStopLike],
    "NDArray",
    "MPLSegmentData",
    dict[float, ColorLike],
    "ColorStops",
    LutCallable,
]
"""Data types that can be passed to the [cmap.Colormap][] constructor."""

ColorStopsLike = ColormapLike  # legacy alias for backwards compatibility

BAD_COLOR = (0.0, 0.0, 0.0, 0.0)


class Colormap:
    """A colormap is a mapping from scalar values to RGB(A) colors.

    The primary way to apply a colormap to data is to call the colormap object with
    scalar values, which will return an array of RGBA colors.  See
    [`Colormap.__call__`][cmap.Colormap.__call__] for details.

    Parameters
    ----------
    value : ColormapLike
        The color data to use for the colormap. Can be a single color, a single
        color stop, a sequence of colors and/or color stops, or a dictionary
        mapping scalar values to colors.

        Any of the following are valid:

        - a `str` containing a recognized string colormap name (e.g. `"viridis"`,
          `"magma"`), optionally suffixed with `"_r"` to reverse the colormap
          (e.g. `"viridis"`, `"magma_r"`).
        - An iterable of [ColorLike](../../colors.md#colorlike-objects) values (any
          object that can be cast to a [`Color`][cmap.Color]), or "color-stop-like"
          tuples ( `(float, ColorLike)` where the first element is a scalar value
          specifying the position of the color in the gradient. When using color stops,
          the stop position values should be in the range [0, 1]. If no scalar stop
          positions are given, they will be linearly interpolated between any
          neighboring stops (or 0-1 if there are no stops). A single color (e.g.
          `["red"]` or `{0.5: "red"}`) yields a constant colormap, where `f(x)`
          returns that color for every value of `x`.
        - a `dict` mapping scalar values to color-like values: e.g.
          `{0.0: "red", 0.5: (0, 1, 0), 1.0: "#0000FF"}`.
        - a matplotlib-style [segmentdata
          `dict`](https://matplotlib.org/stable/tutorials/colors/colormap-manipulation.html),
          with keys `"red"`, `"green"`, and `"blue"`, each of which maps to a list of
          tuples of the form `(x, y0, y1)`, or a callable that takes an array of values
          in the range [0, 1] and returns an array of values in the range [0, 1].  See
          the matplotlib docs for more.
        - a `Callable` that takes an array of N values in the range [0, 1] and returns
          an (N, 4) array of RGBA values in the range [0, 1].
    cmap_kwargs : dict[str, Any] | None
        Keyword arguments to pass to the colormap function when `value` is a
        registered colormap name that maps to a callable function. For example:
        `Colormap("cubehelix", cmap_kwargs={"start": 1.0, "rotation": -1.0})`.
        If provided when `value` does not resolve to a callable colormap function, a
        `TypeError` will be raised.
    name : str | None
        A name for the colormap. If None, will be set to the identifier or the string
        `"custom colormap"`.
    identifier : str | None
        The identifier of the colormap. If None, will be set to the name, converted
        to lowercase and with spaces and dashes replaced by underscores.
    category : str | None
        An optional category of the colormap (e.g. `"diverging"`, `"sequential"`).
        Not used internally.
    interpolation : str | bool | None
        The interpolation mode to use when mapping scalar values to colors. Can be
        `"linear"` (default) or `"nearest"`. If `True`, will use `"linear"`, if `False`,
        will use `"nearest"`.  Providing this value will override any interpolation
        from a catalog entry.
    under : ColorLike | None
        The color to use for values below the colormap's range, including negative
        infinity.  When no under color is set, the first color in the colormap is
        used.
    over : ColorLike | None
        The color to use for values above the colormap's range, including positive
        infinity.  When no over color is set, the last color in the colormap is used.
    bad : ColorLike | None
        The color to use for NaN and masked values.  When no bad color is set, they
        are transparent.  Note that infinities are not bad values here: they use
        `under` and `over`.
    neg_inf : ColorLike | None
        The color to use for negative infinity.  When unset, negative infinity uses
        `under`.
    pos_inf : ColorLike | None
        The color to use for positive infinity.  When unset, positive infinity uses
        `over`.
    nan : ColorLike | None
        The color to use for NaN.  When unset, NaN uses `bad`.

    Raises
    ------
    TypeError
        If `cmap_kwargs` is provided and `value` does not resolve to a callable
        colormap function.
    ValueError
        If `value` is a string colormap name that is not found in the catalog.
    """

    __slots__ = (
        "__weakref__",
        "_catalog_name",
        "_has_exceptional",
        "_initialized",
        "_lut_cache",
        "bad_color",
        "category",
        "color_stops",
        "identifier",
        "info",
        "interpolation",
        "name",
        "nan_color",
        "neg_inf_color",
        "over_color",
        "pos_inf_color",
        "under_color",
    )

    color_stops: ColorStops
    """The color stops in the colormap.

    This object is a sequence of color stops: a color
    (RGBA) and a scalar position (0-1) in the gradient.  This is the primary data
    structure used to represent the colormap. See [`ColorStops`][cmap.ColorStops]
    docstring for more information.
    """

    name: str
    """A display name for the colormap.

    If not provided explicitly, and if the colormap is a catalog colormap, this
    will be set to `"namespace:name"`.  If not a catalog colormap, it will be set
    to the `identifier`, or fallback to `"custom colormap"`.
    """

    identifier: str
    """An identifier for the colormaps.

    If not provided, it will be generated from `name` by discarding any
    characters that are not alphanumeric, spaces, dashes, or underscores, converting
    to lowercase, replacing spaces and dashes with underscores, and prefacing with
    `"_"` if the first character is a digit.
    """

    category: str | None
    """An optional category for the colormap.

    If not provided, and if the colormap is a catalog colormap, this will be set to
    the category of the colormap.
    """

    interpolation: Interpolation
    """The interpolation mode to use when mapping scalar values to colors.

    Either `"linear"` or `"nearest"`, where `"linear"` is the default.
    """

    under_color: Color | None
    """A color to use for values below 0, and for negative infinity.

    If provided, and `Colormap.lut` is called with `with_over_under=True`, `under_color`
    will be the third-to-last color in the LUT (`lut[-3]`).
    """

    over_color: Color | None
    """A color to use for values above 1, and for positive infinity.

    If provided, and `Colormap.lut` is called with `with_over_under=True`, `over_color`
    will be the second-to-last color in the LUT (`lut[-2]`).
    """

    bad_color: Color | None
    """A color to use for NaN and masked values when converting scalars to colors.

    If provided, and `Colormap.lut` is called with `with_over_under=True`, `bad_color`
    will be the last color in the LUT (`lut[-1]`).

    `nan_color` overrides it for NaN.  Masked values continue to use `bad_color`.
    """

    neg_inf_color: Color | None
    """A color to use for negative infinity, overriding `under_color`."""

    pos_inf_color: Color | None
    """A color to use for positive infinity, overriding `over_color`."""

    nan_color: Color | None
    """A color to use for NaN, overriding `bad_color`."""

    _catalog_instance: Catalog | None = None

    @classmethod
    def catalog(cls) -> Catalog:
        """Return the global colormaps catalog."""
        if cls._catalog_instance is None:
            cls._catalog_instance = Catalog()
        return cls._catalog_instance

    def __init__(
        self,
        value: ColormapLike,
        *,
        name: str | None = None,
        identifier: str | None = None,
        category: str | None = None,
        interpolation: Interpolation | bool | None = None,
        under: ColorLike | None = None,
        over: ColorLike | None = None,
        bad: ColorLike | None = None,
        neg_inf: ColorLike | None = None,
        pos_inf: ColorLike | None = None,
        nan: ColorLike | None = None,
        cmap_kwargs: dict[str, Any] | None = None,
    ) -> None:
        self.info: CatalogItem | None = None
        # the catalog name that alone rebuilds this colormap, if nothing overrode it
        self._catalog_name: str | None = None

        if isinstance(value, str):
            rev = value.endswith("_r")
            info = self.catalog()[value[:-2] if rev else value]
            # every other constructor argument must be listed here: one that is
            # missed is silently dropped when this colormap serializes or pickles
            # as its bare name
            overrides = (name, identifier, category, interpolation, cmap_kwargs)
            extremes = (under, over, bad, neg_inf, pos_inf, nan)
            if all(v is None for v in (*overrides, *extremes)):
                self._catalog_name = info.qualified_name + ("_r" if rev else "")
            name = name or f"{info.qualified_name}{'_r' if rev else ''}"
            category = category or info.category
            # the record's directional colors follow the ends they extend, so a "_r"
            # name swaps them.  Swapping here rather than after the lines below keeps
            # an explicit `under=`/`over=` argument on the end the caller named.
            info_under, info_over = (
                (info.over, info.under) if rev else (info.under, info.over)
            )
            over = info_over if over is None else over
            under = info_under if under is None else under
            bad = info.bad if bad is None else bad
            self.info = info

            # Check if cmap_kwargs is provided for a non-callable colormap
            if cmap_kwargs and not callable(info.data):
                raise TypeError(
                    f"Cannot apply cmap_kwargs to colormap {info.name!r}: "
                    "colormap is not a parametrized callable"
                )

            if isinstance(info.data, list):
                if not info.data:  # pragma: no cover
                    raise ValueError(f"Catalog colormap {info.name!r} has no data")
                ld = len(info.data[0])
                if ld == 2:
                    # if it's a list of tuples, it's a list of color stops
                    stops = ColorStops._from_uniform_stops(info.data)
                elif ld in (3, 4):
                    stops = ColorStops._from_colorarray_like(info.data)
                else:  # pragma: no cover
                    raise ValueError(
                        f"Invalid catalog colormap data for {info.name!r}: {info.data}"
                    )
            else:
                _data: ColormapLike
                if cmap_kwargs:
                    _data = partial(cast("Callable", info.data), **cmap_kwargs)
                else:
                    _data = info.data
                stops = _parse_colorstops(_data)
            if interpolation is None:
                interpolation = info.interpolation
            if rev:
                stops = stops.reversed()
        elif isinstance(value, Colormap):
            name = name or value.name
            identifier = identifier or value.identifier
            self.info = value.info
            category = category or value.category
            if interpolation is None:
                interpolation = value.interpolation
            stops = value.color_stops
        else:
            stops = _parse_colorstops(value)

        name = name or identifier
        if not name:
            name = value if isinstance(value, str) else "custom colormap"

        self.interpolation = _norm_interp(interpolation)
        if stops._interpolation != self.interpolation:
            # stops may be owned by the caller: don't write the mode into it
            stops = stops._with_interpolation(self.interpolation)
        self.color_stops = stops
        self.name = name
        self.identifier = _make_identifier(identifier or name)
        self.category = category

        self.under_color = None if under is None else Color(under)
        self.over_color = None if over is None else Color(over)
        self.bad_color = None if bad is None else Color(bad)
        self.neg_inf_color = None if neg_inf is None else Color(neg_inf)
        self.pos_inf_color = None if pos_inf is None else Color(pos_inf)
        self.nan_color = None if nan is None else Color(nan)
        # unset: __call__ takes the same path it did before these colors existed
        self._has_exceptional = any(
            c is not None
            for c in (
                self.neg_inf_color,
                self.pos_inf_color,
                self.nan_color,
            )
        )

        self._lut_cache: dict[LutCacheKey, np.ndarray] = {}
        self._initialized = True

    @overload
    def __call__(
        self,
        x: NDArray | Iterable[float],
        *,
        N: int = 256,
        gamma: float = 1,
        bytes: bool = False,
    ) -> NDArray[np.float64]: ...
    @overload
    def __call__(
        self,
        x: float,
        *,
        N: int = 256,
        gamma: float = 1,
        bytes: Literal[False] = False,
    ) -> Color: ...
    @overload
    def __call__(
        self, x: float, *, N: int = 256, gamma: float = 1, bytes: Literal[True]
    ) -> RGBABytes: ...
    @overload
    def __call__(
        self, x: float, *, N: int = 256, gamma: float = 1, bytes: bool
    ) -> Color | RGBABytes: ...
    def __call__(
        self,
        x: float | NDArray | Iterable[float],
        *,
        N: int = 256,
        gamma: float = 1,
        bytes: bool = False,
    ) -> Color | RGBABytes | NDArray[np.float64]:
        r"""Map scalar values in X to an RGBA array.

        This is the primary API for "using" a `cmap.Colormap` to map scalar values to
        colors.

        The dtype of x matters.  If x is an integer dtype, then it is interpreted as
        (fancy) indexing directly into the LUT.  If x is a float, then it is assumed to
        be a normalized value in [0, 1] and will be mapped linearly to the nearest color
        in the LUT (use a higher N for finer sampling).

        For float input, values outside the [0, 1] range and values that are not
        finite do not map into the ramp:

        - values below 0 use `under_color` (when unset, the first color in the
          colormap), and values above 1 use `over_color` (when unset, the last).
        - negative and positive infinity use `neg_inf_color` and `pos_inf_color`
          (when unset, `under_color` and `over_color`).
        - NaN uses `nan_color` (when unset, `bad_color`, which is itself transparent
          when unset).  Entries masked by a `numpy.ma` masked array use `bad_color`,
          whatever value they hide.

        For integer input, which indexes the LUT directly, an index at or beyond N
        uses `over_color`, and a negative index uses `under_color` rather than
        wrapping around.

        Parameters
        ----------
        x : float | array-like
            The scalar values to map to colors. If `x` is a float, a single color object
            will be returned. If x is an array-like, an array of RGBA colors will be
            returned with shape `x.shape + (4,)`.  See note above about the dtype of x.
        N : int
            Number of samples in the LUT. This is used to determine the resolution of
            the mapping (by default, 256).  Note that depending on the data being
            mapped, N can cause slight rounding errors in some cases.
            N of 256 is the default in matplotlib, so it is here as well, but note that
            N=255 (odd numbered) will result in an exact color match being returned for
            a value of 0.5 in a colormap with an odd number of colors.
        gamma : float
            The gamma value to use when creating the LUT.
        bytes : bool
            If False (default), the returned RGBA values will be floats in the
            interval ``[0, 1]`` otherwise they will be `numpy.uint8`\s in the
            interval ``[0, 255]``.  For scalar `x`, `bytes=True` returns a tuple of
            four `numpy.uint8` (as matplotlib does) rather than a `Color`.

        Returns
        -------
        color : Color | tuple | NDArray
            If X is a float, a single `Color` will be returned (or a 4-tuple of
            `numpy.uint8` if `bytes` is True). If x is an array-like, an array of
            RGBA colors will be returned with shape `x.shape + (4,)`

        Examples
        --------
        >>> from cmap import Colormap
        >>> from tifffile import imread
        >>> cmap = Colormap("viridis")
        >>> data = imread('some_path.tif')
        >>> data = data - data.min()  # normalize to 0-1
        >>> data = data / data.max()  # normalize to 0-1
        >>> colored_img = cmap(data)
        """
        lut = self.lut(N=N, gamma=gamma, with_over_under=True)
        # N is re-derived because len(lut) can differ from the requested N (e.g. a
        # "nearest" colormap returns one row per stop).  The lut has three additional
        # colors at the end for under, over, and bad; this is taken before the
        # exceptional rows are appended.
        N = len(lut) - 3
        # row indices: N under, N + 1 over, N + 2 bad, then (only when exceptional
        # colors are set) N + 3 neg_inf, N + 4 pos_inf, N + 5 nan
        nan_row = N + 2
        if self._has_exceptional:
            lut = self._with_exceptional_colors(lut)
            nan_row = N + 5
        if bytes:
            lut = (lut * 255).astype(np.uint8)

        xa = np.array(x, copy=True)
        if not xa.dtype.isnative:
            # Native byteorder is faster.
            xa = xa.byteswap().view(xa.dtype.newbyteorder())
        is_float = xa.dtype.kind == "f"
        if self._has_exceptional and is_float:
            # before the scaling below: it overflows large finite values to infinity
            # (float16 65504), and those are out of range rather than infinite.
            mask_neg_inf = np.isneginf(xa)
            mask_pos_inf = np.isposinf(xa)
        if is_float:
            xa *= N
            # xa == 1 (== N after multiplication) is not out of range.
            xa[xa == N] = N - 1

        mask_under = xa < 0
        mask_over = xa >= N
        if np.ma.is_masked(x):
            mask_masked = x.mask  # type: ignore
            mask_nan = np.isnan(xa) if is_float else False
        else:
            mask_masked = False
            mask_nan = np.isnan(xa)

        with np.errstate(invalid="ignore"):
            # We need this cast for unsigned ints as well as floats
            xa = xa.astype(int)

        xa[mask_under] = N
        xa[mask_over] = N + 1
        if self._has_exceptional and is_float:
            xa[mask_neg_inf] = N + 3
            xa[mask_pos_inf] = N + 4
        xa[mask_nan] = nan_row
        # last, so a masked entry is bad whatever value it hides
        xa[mask_masked] = N + 2

        rgba = lut.take(xa, axis=0, mode="clip")
        if np.iterable(x):
            return rgba
        if bytes:
            return tuple(rgba)
        return Color(rgba)

    def _with_exceptional_colors(self, lut: np.ndarray) -> np.ndarray:
        """Return `lut` with three rows appended, one per exceptional value class.

        Each appended row falls back to the row its class would otherwise have used,
        so routing a class to its own row cannot change any color while that class
        has no color of its own.  `lut` must be an over/under LUT.
        """
        under, over, bad = lut[-3], lut[-2], lut[-1]
        return np.vstack(
            (
                lut,
                under if self.neg_inf_color is None else self.neg_inf_color.rgba,
                over if self.pos_inf_color is None else self.pos_inf_color.rgba,
                bad if self.nan_color is None else self.nan_color.rgba,
            )
        )

    def with_extremes(
        self,
        *,
        bad: ColorLike | None = None,
        under: ColorLike | None = None,
        over: ColorLike | None = None,
        neg_inf: ColorLike | None = None,
        pos_inf: ColorLike | None = None,
        nan: ColorLike | None = None,
    ) -> Colormap:
        """Return a copy of the colormap with new extreme values.

        Colors that are not passed are carried over from this colormap, as in
        matplotlib.
        """
        return type(self)(
            self.color_stops,
            name=self.name,
            identifier=self.identifier,
            category=self.category,
            interpolation=self.interpolation,
            under=self.under_color if under is None else under,
            over=self.over_color if over is None else over,
            bad=self.bad_color if bad is None else bad,
            neg_inf=self.neg_inf_color if neg_inf is None else neg_inf,
            pos_inf=self.pos_inf_color if pos_inf is None else pos_inf,
            nan=self.nan_color if nan is None else nan,
        )

    @property
    def _extremes(self) -> dict[str, Color | None]:
        """The extreme colors, keyed by their constructor argument name."""
        return {f: getattr(self, f"{f}_color") for f in _EXTREME_FIELDS}

    def _constructor_kwargs(self) -> dict[str, Any]:
        """Every keyword argument needed to rebuild this colormap from its stops."""
        kwargs: dict[str, Any] = {
            "name": self.name,
            "identifier": self.identifier,
            "category": self.category,
            "interpolation": self.interpolation,
        }
        kwargs.update({k: v for k, v in self._extremes.items() if v is not None})
        return kwargs

    def as_dict(self) -> ColormapDict:
        """Return a dictionary representation of the colormap.

        The returned dictionary is suitable for serialization, or for passing to the
        Colormap constructor.

        Note that a colormap backed by a lut function is sampled into fixed stops
        here; use `pickle` or `copy` to duplicate one without resampling.
        """
        d: ColormapDict = {
            "name": self.name,
            "identifier": self.identifier,
            "category": self.category,
            "value": [(p, list(c)) for p, c in self.color_stops],
        }
        # optional keys, written only when they hold non-default state: `value` is
        # always stops, which the constructor reads as linear.
        if self.interpolation != "linear":
            d["interpolation"] = self.interpolation
        for field, color in self._extremes.items():
            if color is not None:
                d[field] = list(color)  # type: ignore[literal-required]
        return d

    def lut(
        self, N: int = 256, gamma: float = 1, *, with_over_under: bool = False
    ) -> np.ndarray:
        """Return a lookup table (LUT) for the colormap.

        The returned LUT is a numpy array of RGBA values, with shape (N, 4), where N is
        the number of requested colors in the LUT. If `with_over_under`
        is `True` the returned shape will be (N + 3, 4), where index N is the under
        color, index N + 1 is the over color, and index N + 2 is the bad color (used
        for NaN and masked values).  The `neg_inf`, `pos_inf` and `nan` colors are
        not part of the LUT; `__call__` applies them.

        The LUT can be used to map scalar values (that have been normalized to 0-1) to
        colors, using fancy indexing or `np.take`.

        The output of this function is used by the `__call__` method, but may also
        be used directly by users.

        LUTs of a particular size and gamma value are cached.

        Parameters
        ----------
        N : int
            The number of colors in the LUT.
        gamma : float
            The gamma value to use for the LUT.
        with_over_under : bool
            If True, the LUT will include the under, over, and bad colors as the
            last three colors in the LUT.  If False, the LUT will only include the
            colors defined by the color_stops.
        """
        key = (N, gamma, with_over_under)
        if key not in self._lut_cache:
            lut = self.color_stops.to_lut(N, gamma)

            if with_over_under:
                under = lut[0] if self.under_color is None else self.under_color.rgba
                over = lut[-1] if self.over_color is None else self.over_color.rgba
                bad = BAD_COLOR if self.bad_color is None else self.bad_color.rgba
                # expand (N, 4) lut to (N+3, 4) to include under, over, and bad colors
                lut = np.vstack((lut, np.zeros((3, 4))))
                lut[-3] = under
                lut[-2] = over
                lut[-1] = bad

            self._lut_cache[key] = lut

        return self._lut_cache[key]

    def iter_colors(self, N: Iterable[float] | int | None = None) -> Iterator[Color]:
        """Return a list of N color objects sampled evenly over the range of the LUT.

        If N is an integer, it will return a list of N colors spanning the full range
        of the colormap. If N is an iterable, it will return a list of colors at the
        positions specified by the iterable.

        Parameters
        ----------
        N : int | Iterable[float] | None
            The number of colors to return, or an iterable of positions to sample. If
            not provided (the default), N will be set to the number of colors in the
            colormap.

        Yields
        ------
        color: Color
            Color objects.
        """
        if N is None:
            N = self.num_colors
        nums = np.linspace(0, 1, N) if isinstance(N, int) else np.asarray(N)
        for c in self(nums, N=len(nums)):
            yield Color(c)

    def reversed(self, name: str | None = None) -> Colormap:
        """Return a new Colormap, with reversed colors.

        `under`/`over` and `neg_inf`/`pos_inf` are swapped, since they name the ends
        they extend.  The other extreme colors and the interpolation carry over.

        Parameters
        ----------
        name: str | None
            By default, the name of the new colormap will be the name of the original
            colormap with "_r" appended. If the original colormap name ends in "_r", the
            new colormap name will be the original name with "_r" removed. If the name
            argument is provided, it will be used as the name of the new colormap.
        """
        if name is None:
            name = self.name[:-2] if self.name.endswith("_r") else f"{self.name}_r"

        # `identifier` is not carried: it is derived from the name, which changed here
        return type(self)(
            self.color_stops.reversed(),
            name=name,
            category=self.category,
            interpolation=self.interpolation,
            # under/over and neg_inf/pos_inf name the ends they extend, so they follow
            under=self.over_color,
            over=self.under_color,
            neg_inf=self.pos_inf_color,
            pos_inf=self.neg_inf_color,
            bad=self.bad_color,
            nan=self.nan_color,
        )

    def shifted(
        self,
        shift: float = 0.5,
        name: str | None = None,
        mode: Literal["wrap", "clip"] = "wrap",
    ) -> Colormap:
        """Return a new Colormap, with colors shifted by a scalar value.

        This method shifts the stops in the colormap by a scalar value.
        It makes most sense for cyclic colormaps, but can be used with any colormap.

        Parameters
        ----------
        shift : float
            The amount to shift the colormap.  Positive values shift the colormap
            towards the end, negative values shift the colormap towards the beginning.
        name : str
            A new name for the colormap.  If not provided, the name of the new colormap
            will be the name of the original colormap with "_shifted{shift}" appended.
        mode : {'wrap', 'clip'}, optional
            The mode to use when shifting the colormap.  Must be one of 'wrap' or
            'clip'. If 'wrap', the colormap will be shifted and wrapped around the ends.
            If 'clip', the colormap will be shifted and the colors at the ends will be
            clipped and/or repeated as necessary.

        Returns
        -------
        Colormap
            A new colormap with the colors shifted.
        """
        if name is None:
            name = f"{self.name}_shifted{shift}"

        return type(self)(
            self.color_stops.shifted(shift=shift, mode=mode),
            name=name,
            category=self.category,
            interpolation=self.interpolation,
            under=self.under_color,
            over=self.over_color,
            bad=self.bad_color,
            neg_inf=self.neg_inf_color,
            pos_inf=self.pos_inf_color,
            nan=self.nan_color,
        )

    def to_css(
        self,
        max_stops: int | None = None,
        angle: int = 90,
        radial: bool = False,
        as_hex: bool = False,
    ) -> str:
        """Return a CSS representation of the colormap as a linear or radial gradient.

        Parameters
        ----------
        max_stops : int, optional
            May be used to limit the number of color stops in the css.
        angle : int, optional
            Angle of the gradient in degrees. by default 90. (ignored for radial)
        radial : bool, optional
            If `True`, return a radial gradient, by default False.
        as_hex : bool, optional
            If `True`, return colors as hex strings, by default use `rgba()` strings.

        Examples
        --------
        >>> from cmap import Colormap
        >>> print(Colormap("brg").to_css())
        background: rgb(0, 0, 255);
        background: linear-gradient(
            90deg, rgb(0, 0, 255) 0%, rgb(255, 0, 0) 50%, rgb(0, 255, 0) 100%
        );
        """
        return self.color_stops.to_css(
            max_stops=max_stops, angle=angle, radial=radial, as_hex=as_hex
        )

    @property
    def num_colors(self) -> int:
        """The number of colors in this colormap."""
        return len(self.color_stops)

    def __setattr__(self, _name: str, _value: Any) -> None:
        if getattr(self, "_initialized", False):
            raise AttributeError("Colormap is immutable")
        object.__setattr__(self, _name, _value)

    def __reduce__(self) -> str | tuple[Any, ...]:
        # for pickle. An unmodified catalog colormap goes through as its name, which
        # also restores `info`.
        if self._catalog_name is not None:
            return self.__class__, (self._catalog_name,)
        # The stops go through as the object rather than as as_dict()'s samples, so a
        # colormap backed by a lut function keeps the function.
        return _rebuild_colormap, (
            self.__class__,
            self.color_stops,
            self._constructor_kwargs(),
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Colormap):
            try:
                other = Colormap(other)  # type: ignore
            except Exception:
                return NotImplemented

        return (
            self.color_stops == other.color_stops
            and self.under_color == other.under_color
            and self.over_color == other.over_color
            and self.bad_color == other.bad_color
            and self.neg_inf_color == other.neg_inf_color
            and self.pos_inf_color == other.pos_inf_color
            and self.nan_color == other.nan_color
            and self.interpolation == other.interpolation
        )

    # -------------------------- reprs ----------------------------------

    def __repr__(self) -> str:
        return f"Colormap(name={self.name!r}, <{self.num_colors} colors>)"

    def _repr_png_(
        self, *, width: int = 512, height: int = 48, img: np.ndarray | None = None
    ) -> bytes:
        """Generate a PNG representation of the Colormap."""
        from ._png import encode_png

        X = img if img is not None else np.tile(np.linspace(0, 1, width), (height, 1))
        return encode_png(self(X, bytes=True))

    def _repr_html_(self) -> str:
        """Generate an HTML representation of the Colormap."""
        png_base64 = base64.b64encode(self._repr_png_()).decode("ascii")

        html = (
            '<div style="vertical-align: middle;">'
            f"<strong>{self.name}</strong> "
            "</div>"
            '<div class="cmap"><img '
            f'alt="{self.name} colormap" '
            f'title="{self.name}" '
            'style="border: 1px solid #555;" '
            f'src="data:image/png;base64,{png_base64}"></div>'
        )
        if any(
            x is not None for x in (self.under_color, self.over_color, self.bad_color)
        ):
            html += (
                '<div style="vertical-align: middle; '
                "max-width: 514px; "
                'display: flex; justify-content: space-between;">'
                '<div style="float: left;">'
                f"{_html_color_patch(self.under_color)} under"
                "</div>"
                '<div style="margin: 0 auto; display: inline-block;">'
                f"bad {_html_color_patch(self.bad_color or Color(BAD_COLOR))}"
                "</div>"
                '<div style="float: right;">'
                f"over {_html_color_patch(self.over_color)}"
                "</div>"
            )
        if self._has_exceptional:
            patches = (
                ("neg_inf", self.neg_inf_color),
                ("pos_inf", self.pos_inf_color),
                ("nan", self.nan_color),
            )
            swatches = " ".join(
                f"{name} {_html_color_patch(c)}" for name, c in patches if c is not None
            )
            html += (
                '<div style="vertical-align: middle; max-width: 514px;">'
                f"{swatches}</div>"
            )

        return html

    def __rich_repr__(self) -> Any:
        return _external.rich_print_colormap(self)  # side effect

    # -------------------------- PYDANTIC SUPPORT -----------------------------------

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        from pydantic_core import core_schema

        schema = handler(Any)

        def _serialize(obj: Colormap) -> Any:
            return obj._catalog_name or obj.as_dict()

        ser = core_schema.plain_serializer_function_ser_schema(_serialize)
        return core_schema.no_info_after_validator_function(
            cls._validate, schema, serialization=ser
        )

    @classmethod
    def __get_validators__(cls) -> Iterator[Callable]:
        yield cls._validate  # pydantic validator

    @classmethod
    def _validate(cls, v: Any) -> Colormap:
        if isinstance(v, cls):
            return v  # pragma: no cover
        return cls(**v) if isinstance(v, dict) else cls(v)

    # pysgnal.EventedModel support
    def _json_encode(self) -> ColormapDict:
        return self.as_dict()

    # ------------------------- THIRD PARTY SUPPORT ---------------------------------

    def to_matplotlib(
        self, N: int = 256, gamma: float = 1.0
    ) -> matplotlib.colors.Colormap:
        """Return a matplotlib colormap."""
        return _external.to_mpl(self, N=N, gamma=gamma)

    to_mpl = to_matplotlib  # alias

    def to_vispy(self) -> vispy.color.Colormap:
        """Return a vispy colormap."""
        return _external.to_vispy(self)

    def to_pygfx(
        self, N: int = 256, *, as_view: bool | None = None
    ) -> pygfx.TextureMap:
        """Return a pygfx TextureMap.

        Note that it is recommended to use at least 256 colors for the LUT.
        https://github.com/pygfx/pygfx/pull/1025#issuecomment-2706170445
        """
        if as_view is not None:
            warnings.warn(
                "as_view argument is deprecated and does nothing",
                DeprecationWarning,
                stacklevel=2,
            )
        return _external.to_pygfx(self, N=N)

    def to_napari(self) -> napari.utils.colormaps.Colormap:
        """Return a napari colormap.

        https://napari.org/stable/api/napari.utils.Colormap.html
        """
        return _external.to_napari(self)

    def to_plotly(self) -> list[list[float | str]]:
        """Return a plotly colorscale."""
        return _external.to_plotly(self)

    def to_bokeh(self, N: int = 256) -> bokeh.models.LinearColorMapper:
        """Return a bokeh colorscale, with N color samples from the colormap.

        https://docs.bokeh.org/en/latest/docs/reference/models/mappers.html

        Parameters
        ----------
        N : int, optional
            Number of colors to sample from the colormap, by default 256.
        """
        return _external.to_bokeh(self, N=N)

    def to_altair(self, N: int = 256) -> list[str]:
        """Return an altair colorscale with N color samples from the colormap.

        Suitable for passing to the range parameter of altair.Scale.
        https://altair-viz.github.io/user_guide/customization.html#color-domain-and-range
        """
        return _external.to_altair(self, N=N)

    def to_gee(self, N: int = 256) -> list[str]:
        """Return a Google Earth Engine palette with N color samples from the colormap.

        Suitable for passing to the palette parameter of Google Earth Engine
        visualizations. See:
        https://developers.google.com/earth-engine/guides/image_visualization
        """
        return _external.to_gee(self, N=N)

    def to_viscm(
        self, dpi: int = 100, dest: str | None = None
    ) -> matplotlib.figure.Figure:
        """Plot colormap using viscm.  (Requires viscm to be installed.).

        See <https://github.com/matplotlib/viscm> for details

        Parameters
        ----------
        dpi : int, optional
            dpi for saved image. Defaults to 100.
        dest : str, optional
            If provided, the image will be saved to this path. Defaults to None.

        Returns
        -------
        fig : matplotlib.figure.Figure
            The figure object containing the plot.
        """
        return _external.viscm_plot(self, dpi, dest)

    def to_pyqtgraph(self) -> pyqtgraph.ColorMap:
        """Return a `pyqtgraph.ColorMap`."""
        return _external.to_pyqtgraph(self)


def _rebuild_colormap(
    cls: type[Colormap], value: ColormapLike, kwargs: dict[str, Any]
) -> Colormap:
    # pickle's two-tuple reduce form passes positional arguments only, and the rest of
    # the colormap's state is keyword-only
    return cls(value, **kwargs)


class ColorStop(NamedTuple):
    """A color stop in a color gradient.

    Just a named tuple with a `position` (`float`) and a `color` (`cmap.Color`).

    Attributes
    ----------
    position : float
        The position of the color stop in the gradient, between 0 and 1.
    color : cmap.Color
        The color at the position in the gradient.  This is a `cmap.Color` object.
        The color can be any object that can be cast to a `Color`, including a string,
        or 3/4-sequence of RGB(A) values.
    """

    position: float
    color: Color


def _norm_interp(interp: Interpolation | bool | str | None) -> Interpolation:
    if isinstance(interp, bool):
        return "linear" if interp else "nearest"
    if interp is None:
        return "linear"
    if interp not in {"linear", "nearest"}:
        raise ValueError(
            f"Invalid interpolation mode: {interp!r}. "
            "Must be one of 'linear' or 'nearest'"
        )
    return cast("Interpolation", interp)


class ColorStops(Sequence[ColorStop]):
    """A sequence of color stops in a color gradient.

    Convenience class allowing various operations on a sequence of color stops,
    including casting to an (N, 5) array (e.g. `np.asarray(ColorStops(...))`)

    This is the main internal representation of a colormap, and is used to construct
    the LUT used in the Colormap.__call__ method.

    Parameters
    ----------
    stops : array-like, optional
        An array of color stops, by default None (must provide either stops or lut_func)
        The array must be an (N, 5) array, where the first column is the position
        (0-1) and the remaining columns are the color (RGBA, 0-1).
    lut_func : callable, optional
        A callable that takes a single argument (an (N,) array of positions) and
        returns an (N, 3) RGB or (N, 4) RGBA array.  This will generate the LUT
        instead of the stops array.  If provided, the stops argument will be ignored.
    interpolation : str, optional
        Interpolation mode.  Must be one of 'linear' (or `True`) or 'nearest' (or
        `False`). Defaults to 'linear'.
    """

    _stops: np.ndarray  # internally, stored as an (N, 5) array
    _lut_func: LutCallable | None  # overrides if provided

    def __init__(
        self,
        stops: np.ndarray | Iterable[tuple[float, Color]] | None = None,
        *,
        lut_func: LutCallable | None = None,
        interpolation: Interpolation | bool = "linear",
    ) -> None:
        self._interpolation = _norm_interp(interpolation)
        self._lut_func: LutCallable | None = None
        if lut_func is not None:
            self._lut_func = lut_func
            if stops is not None:  # pragma: no cover
                warnings.warn(
                    "lut_func argument overrides stops argument. Don't pass both.",
                    stacklevel=2,
                )

            stops = np.linspace(0, 1, 256)
            colors = self._call_lut_func(stops)
            stop_colors = np.concatenate([stops[:, None], colors], axis=1)
            self._stops = stop_colors
        else:
            if stops is None:  # pragma: no cover
                raise ValueError("Must pass either stops or callable")

            # the internal representation is an (N, 5) array
            # the first column is the stop position, the next 4 are the RGBA values
            if isinstance(stops, np.ndarray):
                if len(stops.shape) != 2 or stops.shape[1] != 5:
                    raise ValueError("Expected (N, 5) array")  # pragma: no cover
                self._stops = stops
            else:
                self._stops = np.array([(p, *tuple(c)) for p, c in stops])

    def _call_lut_func(self, X: np.ndarray) -> np.ndarray:
        if self._lut_func is None:
            raise ValueError("No lut_func provided")  # pragma: no cover
        colors: np.ndarray = np.atleast_2d(np.clip(self._lut_func(X), 0, 1))
        if colors.shape[1] == 3:
            colors = np.concatenate([colors, np.ones((len(X), 1))], axis=1)
        elif colors.shape[1] != 4:
            raise ValueError("lut_func must return RGB or RGBA values")
        return colors

    @classmethod
    def parse(cls, colors: ColormapLike) -> ColorStops:
        """Parse any colorstops-like object into a ColorStops object.

        Each item in `colors` can be a color, or a 2-tuple of (position, color), where
        position (the "stop" along a color gradient) is a float between 0 and 1.  Where
        not provided, color positions will be evenly distributed between neighboring
        specified positions (if `fill_mode` is 'neighboring') or will be replaced with
        `index / (len(colors)-1)` (if `fill_mode` is 'fractional').

        Colors can be expressed as anything that can be converted to a Color, including
        a string, or 3/4-sequence of RGB(A) values.


        Parameters
        ----------
        colors : str | Iterable[Any]
            Colors and (optional) stop positions.

        Returns
        -------
        ColorStops
            A sequence of color stops.
        """
        return _parse_colorstops(colors, cls=cls)

    @classmethod
    def _from_uniform_stops(
        cls, stops: Sequence[tuple[float, Sequence[float]]]
    ) -> ColorStops:
        """Create a ColorStops object from a sequence of uniform stops.

        Faster constructor for a list of [(position, (r, g, b, a?)), ...] tuples.
        This performs no color checking, clipping, or normalization.
        """
        ary = np.asarray([(x, *rest) for x, rest in stops])
        if ary.shape[1] == 4:
            ary = np.concatenate([ary, np.ones((len(ary), 1))], axis=1)
        return cls(ary)

    @classmethod
    def _from_colorarray_like(cls, colors: ArrayLike) -> ColorStops:
        """Create a ColorStops object from a sequence of colors.

        Faster constructor for a list of [(r, g, b, a?), ...] colors
        This performs no color checking, clipping, or normalization.
        """
        ary = np.asarray(colors)
        if np.issubdtype(ary.dtype, np.integer):
            ary = ary / 255
        if ary.shape[1] == 3:
            ary = np.concatenate([ary, np.ones((len(ary), 1))], axis=1)
        stops = np.linspace(0, 1, len(ary))
        return cls(np.concatenate([stops[:, None], ary], axis=1))

    @property
    def stops(self) -> tuple[np.floating, ...]:
        """Return tuple of color stop positions."""
        return tuple(self._stops[:, 0])

    @property
    def colors(self) -> tuple[Color, ...]:
        """Return all colors as Color objects."""
        return tuple(Color(c) for c in self.color_array)

    @property
    def color_array(self) -> np.ndarray:
        """Return an (N, 4) array of RGBA values."""
        return self._stops[:, 1:]

    @property
    def lut_func(self) -> LutCallable | None:
        """Callable that generates this colormap's colors, or None if defined by stops.

        Evaluating it gives exact colors at arbitrary positions, unlike `stops` and
        `color_array`, which hold a 256-point sampling.  It is the stored callable,
        so its output is not clipped and may be RGB rather than RGBA.
        """
        return self._lut_func

    def __len__(self) -> int:
        return len(self._stops)

    @overload
    def __getitem__(self, key: int) -> ColorStop: ...
    @overload
    def __getitem__(self, key: slice) -> ColorStops: ...
    @overload
    def __getitem__(self, key: tuple) -> np.ndarray: ...
    def __getitem__(
        self, key: int | slice | tuple
    ) -> ColorStop | ColorStops | np.ndarray:
        """Get an item or slice of the color stops.

        If key is an integer, return a single `ColorStop` tuple.
        If key is a slice, return a new `ColorStops` object.
        If key is a tuple, return a numpy array (standard numpy indexing).
        """
        # sourcery skip: assign-if-exp, reintroduce-else
        if isinstance(key, slice):
            return ColorStops(self._stops[key])
        if isinstance(key, tuple):
            return np.asarray(self)[key]  # type: ignore
        pos, *rgba = self._stops[key]
        return ColorStop(pos, Color(rgba))

    def __reversed__(self) -> Iterator[ColorStop]:
        # this for the reversed() builtin ... when iterating single
        # ColorStops.  But see the reversed() method below for when
        # you want to create a new ColorStops object that is "permanently"
        # reversed.
        for pos, *rgba in self._stops[::-1]:
            # reverse the colors, but not the positions
            yield ColorStop(1 - pos, Color(rgba))

    def __array__(self, dtype: npt.DTypeLike | None = None) -> np.ndarray:
        """Return (N, 5) array, N rows of (position, r, g, b, a)."""
        return self._stops if dtype is None else self._stops.astype(dtype)

    def __repr__(self) -> str:
        """Return a string representation of the ColorStops."""
        if self._lut_func is not None:
            f = self._lut_func
            rev = ""
            if self._is_reversed_lut_func(f):
                f = f.args[0]
                rev = " <reversed>"
            name = f"{f.__module__}{f.__qualname__}"
            return f"ColorStops(lut_func={name!r}{rev})"
        m = ",\n  ".join(repr((pos.item(), Color(rgba))) for pos, *rgba in self._stops)
        return f"ColorStops(\n  {m}\n)"

    def __eq__(self, __o: object) -> bool:
        if not isinstance(__o, ColorStops):
            try:
                __o = ColorStops.parse(__o)  # type: ignore
            except Exception:
                return NotImplemented
        # (`allclose` raises if the shapes can't be broadcast together)
        return self._stops.shape == __o._stops.shape and bool(
            np.allclose(self._stops, __o._stops)
        )

    def to_lut(self, N: int = 256, gamma: float = 1.0) -> np.ndarray:
        """Create (N, 4) LUT of RGBA values from 0-1, interpolated between color stops.

        Parameters
        ----------
        N : int
            Number of colors to return.
        gamma : float
            Gamma correction to apply to the colors.
        """
        if self._interpolation == "nearest":
            return self.color_array

        if self._lut_func is not None:
            return self._call_lut_func(np.linspace(0, 1, N) ** gamma)

        # the 50 is a magic number... we're just saying "if a lot of colors are being
        # requested, and that number is one more than the number of stops, then just
        # return color_array without interpolation.  This is a bit of a hack, but it
        # avoids some edge cases of rounding errors.  Could be done better.
        if 50 < len(self._stops) == N + 1:
            # no interpolation needed
            return self.color_array
        return _interpolate_stops(N, self._stops, gamma)

    def to_css(
        self,
        max_stops: int | None = None,
        angle: int = 90,
        radial: bool = False,
        as_hex: bool = False,
    ) -> str:
        """Return a CSS representation of the color stops.

        Parameters
        ----------
        max_stops : int, optional
            May be used to limit the number of color stops in the css.
        angle : int, optional
            Angle of the gradient in degrees. by default 90. (ignored for radial)
        radial : bool, optional
            If `True`, return a radial gradient, by default False.
        as_hex : bool, optional
            If `True`, return colors as hex strings, by default use `rgba()` strings.
        """
        if max_stops and len(self._stops) > max_stops:
            stops: tuple[np.floating, ...] = tuple(np.linspace(0, 1, max_stops))
            colors = tuple(Color(c) for c in self.to_lut(max_stops))
        else:
            stops, colors = self.stops, self.colors
        if not colors:
            return ""
        out = f"background: {colors[0].hex if as_hex else colors[0].rgba_string};\n"
        type_ = "radial" if radial else "linear"
        if self._interpolation == "nearest":
            # if we're using nearest interpolation, for css we can create double stops
            # with two colors to get the same effect.
            # https://blog.prototypr.io/css-only-multi-color-backgrounds-4d96a5569a20

            # FIXME: this actually just ignores stop info... but we should be able
            # to make non-interpolated css that isn't just evenly spaced.
            # I think we have the same problem with the real colormaps too though.
            # (mpl ListedColormap assumes even spacing too though, so this is unlikely
            # to be a problem in practice)
            midpoints = np.linspace(0, 1, len(colors) + 1)[1:-1]
            _midstops = []
            for m, (c1, c2) in zip(midpoints, itertools.pairwise(colors), strict=False):
                s1 = f"{c1.hex if as_hex else c1.rgba_string} {m * 100:g}%"
                s2 = f"{c2.hex if as_hex else c2.rgba_string} {m * 100:g}%"
                _midstops.extend([s1, s2])
            _stops = ", ".join(_midstops)
        else:
            _stops = ", ".join(
                [
                    f"{c.hex if as_hex else c.rgba_string} {s * 100:g}%"
                    for c, s in zip(colors, stops, strict=False)
                ]
            )
        angle_ = "" if radial else f"{angle}deg, "
        out += f"background: {type_}-gradient({angle_}{_stops});\n"
        return out

    # Helper ensuring picklability of the reversed cmap.
    @staticmethod
    def _reverser(func: LutCallable, x: NDArray) -> NDArray:
        return func(1 - x)

    def _is_reversed_lut_func(self, f: Callable) -> TypeGuard[partial]:
        return isinstance(f, partial) and f.func is self._reverser

    def _with_interpolation(self, interpolation: Interpolation) -> ColorStops:
        """Return a copy of self, with a different interpolation mode.

        A shallow copy: rebuilding from `_lut_func` would call the user's callable
        a second time, which is neither cheap nor guaranteed to be repeatable.
        """
        new = copy(self)
        new._interpolation = interpolation
        return new

    def reversed(self) -> ColorStops:
        """Return a new ColorStops object with reversed colors."""
        if (lut_func := self._lut_func) is not None:
            # check if we're already a reversed lut_func
            if self._is_reversed_lut_func(lut_func):
                # and "unpartialize" it if so
                return type(self)(lut_func=lut_func.args[0])
            else:
                # partial to maintain picklability
                rev_lutfunc = partial(self._reverser, lut_func)
            return type(self)(lut_func=rev_lutfunc)
        # invert the positions in the stops
        rev_stops = self._stops[::-1].copy()
        rev_stops[:, 0] = 1 - rev_stops[:, 0]
        return type(self)(rev_stops, interpolation=self._interpolation)

    def shifted(
        self, shift: float, mode: Literal["wrap", "clip"] = "wrap"
    ) -> ColorStops:
        """Return a new ColorStops object with all positions shifted by `shift`.

        Parameters
        ----------
        shift : float
            The amount to shift the colormap.  Positive values shift the colormap
            towards the end, negative values shift the colormap towards the beginning.
        mode : {'wrap', 'clip'}, optional
            The mode to use when shifting the colormap.  Must be one of 'wrap' or
            'clip'. If 'wrap', the colormap will be shifted and wrapped around the ends.
            If 'clip', the colormap will be shifted and the colors at the ends will be
            clipped and/or repeated as necessary.
        """
        if mode not in {"wrap", "clip"}:  # pragma: no cover
            raise ValueError("mode must be 'wrap' or 'clip'")

        if mode == "wrap":
            stops = _wrap_shift_color_stops(self._stops, shift)
        else:
            stops = self._stops.copy()
            stops[:, 0] += shift
            # throw away stops that are out of bounds
            stops = stops[(stops[:, 0] >= 0) & (stops[:, 0] <= 1)]
        return type(self)(stops, interpolation=self._interpolation)

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        from pydantic_core import core_schema

        schema = handler(Any)
        ser = core_schema.plain_serializer_function_ser_schema(
            lambda x: [(p, list(c)) for p, c in x]
        )
        return core_schema.no_info_after_validator_function(
            cls.parse, schema, serialization=ser
        )

    @classmethod
    def __get_validators__(cls) -> Iterator[Callable]:
        yield cls.parse  # pydantic validator

    def _json_encode(self) -> list:
        return cast("list", self._stops.tolist())


def _fill_stops(
    stops: Iterable[float | None],
    fill_mode: Literal["neighboring", "fractional"] = "neighboring",
) -> list[float]:
    """Fill in missing stop positions.

    Replace None values in the list of stop positions with values spaced evenly
    between the nearest non-`None` values.

    Parameters
    ----------
    stops : list[float | None]
        List of stop positions.
    fill_mode : {'neighboring', 'fractional'}, optional
        How to fill in missing stop positions.  If 'neighboring' (the default),
        missing positions will be evenly distributed between the closest specified
        neighboring positions.  If 'fractional', missing stop positions will be
        replaced with `index / (len(colors)-1)`.  For example:

        >>> s = ColorStops.parse(['r', 'y', (0.8,'g'), 'b'])
        >>> s.stops
        # 'y' is halfway between 'r' and 'g'
        (0.0, 0.4, 0.8, 1.0)
        >>> s = ColorStops.parse(['r', 'y', (0.8,'g'), 'b'], fill_mode='fractional')
        >>> s.stops
        # 'y' is 1/3 of the way between 0 and 1
        (0.0, 0.3333333333333333, 0.8, 1.0)

    Examples
    --------
    >>> fill_stops([0.0, None, 0.5, None, 1.0])
    [0.0, 0.25, 0.5, 0.75, 1.0]
    >>> fill_stops([None, None, None])
    [0.0, 0.5, 1.0]
    >>> fill_stops([None, None, 0.8, None, 1.0])
    [0.0, 0.4, 0.8, 0.9, 1.0]
    """
    if fill_mode not in {"neighboring", "fractional"}:
        raise ValueError(  # pragma: no cover
            f"fill_mode must be 'neighboring' or 'fractional', not {fill_mode!r}"
        )

    _stops = list(stops)
    if not _stops:
        return []  # pragma: no cover

    if fill_mode == "fractional":
        N = len(_stops) - 1
        return [i / N if s is None else s for i, s in enumerate(_stops)]

    # make edges 0-1 unless they are explicitly set
    if _stops[0] is None:
        _stops[0] = 0.0
    if _stops[-1] is None:
        _stops[-1] = 1.0

    out: list[float] = []
    last_val: tuple[int, float] = (0, 0.0)
    in_gap = False  # marks whether we are in a series of Nones
    for idx, stop in enumerate(_stops):
        if stop is not None:
            if in_gap:
                # if we are at the first value after a series of Nones, then
                # fill in the Nones with values spaced evenly between the
                # previous value and the current value.
                _idx, _stop = last_val
                filler = np.linspace(_stop, stop, idx - _idx + 1)
                out.extend(filler[1:])
                in_gap = False
            else:
                # otherwise, just append the current value
                out.append(stop)
            last_val = (idx, stop)
        else:
            in_gap = True
    return out


def _interpolate_stops(N: int, data: ArrayLike, gamma: float = 1.0) -> np.ndarray:
    """Intperpolate (R, C) array of values to an (N, C-1) LUT array.

    The input array must have at least 2 columns, where the first column is a
    monotonically increasing list of positions from 0 to 1, and the remaining columns
    are vector values to interpolate between (such as r, g, b, a values). For example:

        [[0.0, 0.0, 0.0, 0.0, 0.0],  # transparent black
         [0.5, 1.0, 0.0, 0.0, 1.0],  # opaque red
         [1.0, 1.0, 1.0, 1.0, 1.0]]  # opaque white

    (Note, this function does not assume 5 columns, and will work with any
    number of columns greater than 1.)

    The output array will have N rows, and C-1 columns (i.e. the first column will
    no longer represent positions, and each row will be an interpolated value of the
    remaining columns of the input array). For a color LUT, each row represents
    the color at an evenly spaced position along the color gradient, from 0 to 1.

    This array can be used to create a color map, or to apply a color gradient to data
    that has been normalized to the range 0-1. (e.g. lut.take(data * (N-1), axis=0))

    Parameters
    ----------
    N : int
        Number of interpolated values to generate in the output LUT.
    data : ArrayLike
        Array of (position, r, g, b, a) values.
    gamma : float, optional
        Gamma correction to apply to the output LUT, by default 1.0

    Returns
    -------
    lut : np.ndarray
        (N, 4) LUT of RGBA values, interpolated between color stops.
    """
    adata = np.atleast_2d(np.array(data))
    if adata.shape[1] < 2:  # pragma: no cover
        raise ValueError("data must have at least 2 columns")

    # make sure the first and last stops are at 0 and 1 ...
    # adding additional control points that copy the first/last color if needed
    if adata[0, 0] != 0.0:
        adata = np.vstack([[0.0, *adata[0, 1:]], adata])
    if adata[-1, 0] != 1.0:
        adata = np.vstack([adata, [1.0, *adata[-1, 1:]]])

    x = adata[:, 0]
    rgba = adata[:, 1:]

    # This is also validated in the ColorMap constructor...
    # so we can skip it here unless this becomes a public function
    # if (np.diff(x) < 0).any():  # pragma: no cover
    #     raise ValueError("Color stops must be in ascending position order")

    # begin generation of lookup table
    if N == 1:
        # convention: use the y = f(x=1) value for a 1-element lookup table
        lut = rgba[-1]
    else:
        # sourcery skip: extract-method
        # scale stop positions to the number of elements (-1) in the LUT
        x = x * (N - 1)
        # create evenly spaced LUT indices with gamma correction
        xind = np.linspace(0, 1, N) ** gamma
        # scale to the number of elements (-1) in the LUT, and exclude exterior values
        xind = ((N - 1) * xind)[1:-1]
        # Find the indices in the scaled positions array `x` that each element in
        # `xind` would need to be inserted before to maintain order.
        ind = np.searchsorted(x, xind)
        # calculate the fractional distance between the two values in `x` that
        # each element in `xind` is between. (this is the position at which we need
        # to sample between the neighboring color stops)
        frac_dist = (xind - x[ind - 1]) / (x[ind] - x[ind - 1])
        # calculate the color at each position in `xind` by linearly interpolating
        # the value at `frac_dist` between the neighboring color stops
        start = rgba[ind - 1]
        length = rgba[ind] - start
        interpolated_points = frac_dist[:, np.newaxis] * length + start
        # concatenate the first and last color stops with the interpolated values
        lut = np.concatenate([[rgba[0]], interpolated_points, [rgba[-1]]])

    # ensure that the lut is confined to values between 0 and 1 by clipping it
    return np.clip(lut, 0.0, 1.0)  # type: ignore


def _map_rgb(mappers: Iterable[LutCallable], ary: NDArray) -> NDArray:
    """Combine multiple LutCallables into single rgb array."""
    return np.stack([_g(np.asarray(ary)) for _g in mappers], axis=-1)


def _mpl_segmentdata_to_stops(
    data: MPLSegmentData, precision: int = 16, N: int = 256, gamma: float = 1.0
) -> list[ColorStopLike] | LutCallable:
    """Convert a matplotlib colormap segmentdata dict to a list of stops.

    Parameters
    ----------
    data : dict
        A matplotlib colormap segmentdata dict, with keys 'red', 'green', 'blue' and
        values that are either a sequence of (X, Y0, Y1) tuples, or a callable
        function that takes an array of indices and returns an array of values.
    precision : int, optional
        The number of decimal places to round the output values to, by default 16
    N : int, optional
        The number of values to generate for the output stops (only used if any value
        in the data dict is a callable), by default 256
    gamma : float, optional
        The gamma correction to apply to the output stops, by default 1.0 (only used
        if any value in the data dict is a callable)

    Returns
    -------
    stops : list[tuple[float, RGBTuple]]
        A list of (position, [r, g, b]) tuples.
    """
    if all(callable(v) for v in data.values()):
        funcs: tuple = (data["red"], data["green"], data["blue"])
        if "alpha" in data:
            funcs = (*funcs, data["alpha"])
        return partial(_map_rgb, funcs)
    if any(callable(v) for v in data.values()):
        raise ValueError(
            "All values in segmentdata dict must be either callable or a sequence"
        )
    keys = ("red", "green", "blue")
    rgb_stops = [[i[:2] for i in data[c]] for c in keys]  # type: ignore
    all_positions = np.array(sorted({i for n in rgb_stops for i, _ in n}))
    rgb = [np.interp(all_positions, *np.asarray(s).T) for s in rgb_stops]
    if "alpha" in data:
        _a = [i[:2] for i in cast("Sequence", data["alpha"])]
        alpha = np.interp(all_positions, *np.asarray(_a).T)
    else:
        alpha = np.ones_like(all_positions)

    rgba = np.stack([*rgb, alpha], axis=1)
    return [(a, tuple(b)) for a, b in zip(all_positions, rgba.tolist(), strict=False)]


def _make_identifier(name: str) -> str:
    """Return a valid Python identifier from a string."""
    out = "".join(c for c in name if c.isalnum() or c in ("_", "-", " ", ":"))
    return out.lower().replace(" ", "_").replace("-", "_").replace(":", "_")


def _is_mpl_segmentdata(obj: Any) -> TypeGuard[MPLSegmentData]:
    """Return True if obj is a matplotlib segmentdata dict."""
    return isinstance(obj, dict) and all(k in obj for k in ("red", "green", "blue"))


def _parse_colorstops(
    val: ColormapLike,
    cls: type[ColorStops] = ColorStops,
) -> ColorStops:
    """Parse `colors` into a sequence of color stops.

    Each item in `colors` can be a color, or a 2-tuple of (position, color), where
    position (the "stop" along a color gradient) is a float between 0 and 1.  Where
    not provided, color positions will be evenly distributed between neighboring
    specified positions (if `fill_mode` is 'neighboring') or will be replaced with
    `index / (len(colors)-1)` (if `fill_mode` is 'fractional').

    Colors can be expressed as anything that can be converted to a Color, including
    a string, or 3/4-sequence of RGB(A) values.

    Parameters
    ----------
    val : str | Iterable[Any]
        Colors and (optional) stop positions.
    cls : type, optional
        The class to instantiate, by default ColorStops

    Returns
    -------
    ColorStops
        A sequence of color stops.
    """
    if callable(val):
        return cls(lut_func=val)

    if isinstance(val, str):
        rev = val.endswith("_r")
        data = Colormap.catalog()[val[:-2] if rev else val]
        stops = _parse_colorstops(data.data, cls=cls)
        stops._interpolation = _norm_interp(data.interpolation)
        return stops.reversed() if rev else stops

    if isinstance(val, cls):
        return val

    _clr_seq: Sequence[ColorLike | ColorStopLike]
    if _is_mpl_segmentdata(val):
        _mpl_stops = _mpl_segmentdata_to_stops(val)
        if callable(_mpl_stops):
            return cls(lut_func=_mpl_stops)
        _clr_seq = _mpl_stops
    elif isinstance(val, dict):
        if not all(isinstance(x, Number) for x in val):
            raise ValueError(
                "If colors is a dict, it must be a mapping from position to color, "
                "or a matplotlib-style segmentdata dict (with 'red', 'green', and "
                "'blue' keys)."
            )
        val = cast("dict[float, ColorLike]", val)
        _clr_seq = [(x, val[x]) for x in sorted(val)]
    else:  # all other iterables
        _clr_seq = list(val)

    if len(_clr_seq) == 1:
        # A single color creates a constant colormap f(x) = c for all x in [0, 1].
        # We duplicate the color at positions 0 and 1, discarding any explicit
        # stop position the user may have provided (which is meaningless for a
        # constant mapping).
        only: Any = _clr_seq[0]
        if isinstance(only, (tuple, list)) and len(only) == 2:
            only = only[1]
        elif (isinstance(only, (tuple, list)) and len(only) == 5) or (
            isinstance(only, np.ndarray) and only.shape == (5,)
        ):
            only = list(only)[1:]
        _clr_seq = [only, only]

    _positions: list[float | None] = []
    _colors: list[Color] = []
    for item in _clr_seq:
        if isinstance(item, (tuple, list)) and len(item) == 2:
            # a 2-tuple cannot be a valid color, so it must be a stop
            _position, item = cast("tuple[float, ColorLike]", item)
        elif (isinstance(item, (tuple, list)) and len(item) == 5) or (
            isinstance(item, np.ndarray) and item.shape == (5,)
        ):
            # 5-element vector must be (position, r, g, b, a)
            _position, *item = cast("Sequence[float]", item)
        else:
            _position = None
        _positions.append(_position)
        _colors.append(Color(item))  # type: ignore  # this will raise if invalid

    if (np.diff([x for x in _positions if x is not None]) < 0).any():
        raise ValueError("Color stops must be in ascending position order")

    _stops = _fill_stops(_positions, "neighboring")  # TODO: expose fill_mode?
    return cls(zip(_stops, _colors, strict=False))


def _html_color_patch(color: Color | None) -> str:
    if color is None:
        return ""
    return (
        f'<div title="{color.hex}" '
        'style="display: inline-block; '
        "width: 1em; height: 1em; "
        "margin: 0; "
        "vertical-align: middle; "
        "border: 1px solid #555; "
        f'background-color: {color.hex};"></div>'
    )


def _wrap_shift_color_stops(data: np.ndarray, shift_amount: float) -> np.ndarray:
    """Shift (N, 5) array of color stops by `shift_amount` and wrap around."""
    out = np.array(data, copy=True)
    # ensure that 0 <= data < 1
    # this is important for dealing with wraparound when shifting
    out[:, 0][out[:, 0] == 1] = 1 - np.finfo(float).eps
    out[:, 0] += shift_amount
    out[:, 0] %= 1
    # sort the array by the first column
    return out[out[:, 0].argsort()]
