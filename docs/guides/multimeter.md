# Multimeter (Draft)

```{warning}
The Multimeter API is **Draft**. Signatures and behavior may change without a
deprecation period. Do not treat it as a stable public contract yet.
```

`esptest.devices.multimeter` provides a facade for GPIB bench multimeters.
Joulescope devices use their own USB streaming protocol and intentionally live
in the separate `esptest.devices.joulescope` module.

```{toctree}
:maxdepth: 2

multimeter_gpib
multimeter_joulescope
```

The module exports `DRAFT = True`. Gate automation on that flag if you need to
wait until the API stabilizes.
