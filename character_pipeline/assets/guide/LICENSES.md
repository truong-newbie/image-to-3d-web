# Guide character asset licenses

The following source assets are used by the build. The generated actions authored
in `procedural_gestures.py` are original project work released under CC0 1.0.

| Asset | Source | Author | License | Use |
|---|---|---|---|---|
| MPFB2 base mesh, targets and `game_engine` rig | [MPFB2 project](https://github.com/makehumancommunity/mpfb2) | MakeHuman Community | CC0 1.0 | Body and skeleton |
| `low-poly`, `eyebrow001`, `short01` | [MakeHuman System Assets](https://static.makehumancommunity.org/assets/assetpacks/makehuman_system_assets.html) | `makehuman_system` | CC0 1.0 | Eyes, eyebrows and short hair |
| `male_elegantsuit01` (or `male_casualsuit01` when unavailable) | [MakeHuman System Assets](https://static.makehumancommunity.org/assets/assetpacks/makehuman_system_assets.html) | `makehuman_system` | CC0 1.0 | `Outfit_vest` |
| `toigo_dress_with_tiered_skirt` | [Dress 01](https://static.makehumancommunity.org/assets/assetpacks/dress01.html) | `MargaretToigo` | CC0 1.0 | `Outfit_aodai`; adapted with a front slit and áo dài colors |
| Universal Animation Library (when matching clips are present) | [Quaternius UAL](https://quaternius.com/packs/universalanimationlibrary.html) | Quaternius | CC0 1.0 | Retarget source clips |
| `idle`, `greet`, `wave`, `point` procedural actions | Project source `character_pipeline/procedural_gestures.py` | TRELLIS contributors | CC0 1.0 | Missing UAL clips / fallback |

The MakeHuman pack pages list the named assets as CC0. The build script checks
that selected `.mhclo` files are present in the two downloaded CC0 archives;
some MHCLO files do not embed their license field, so their license is recorded
from the verified source archive.
Downloaded archives and generated model outputs are local build inputs and are
not committed.
