# Body model

`web/body.glb` is built by `build_body.py` from the Z-Anatomy model
(https://www.z-anatomy.com, by Gauthier Kervyn and contributors, from BodyParts3D by the
Database Center for Life Science), as exported by the z-anatomy-atlas project
(https://github.com/jaydenpcastro-ship-it/z-anatomy-atlas). It is licensed under
Creative Commons Attribution-ShareAlike 4.0 (https://creativecommons.org/licenses/by-sa/4.0/).
The changes: muscles merged per spot and side, decimated, tinted toward their attachments,
attachment patches grouped into tendons, and the skin and bones simplified.

`web/vendor/` holds three.js r170 and its Draco decoder, MIT and Apache 2.0 licensed.
