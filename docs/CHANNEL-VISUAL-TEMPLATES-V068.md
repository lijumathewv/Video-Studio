# Channel visual templates

Templates persist by channel in the external SQLite database. Existing channels receive defaults automatically. Production JSON may supply a project-level `visualTemplate` override without changing the channel.

Supported settings include background/text/accent/panel colours, regular/bold font preferences, heading/subheading sizes, top/bottom text position, margin, safe area, landscape/portrait overrides, timeline/map/collage/comparison/fact-card style dictionaries, optional logo/watermark filenames, and watermark opacity.

Logo and watermark files must be PNG/JPEG/WebP files in the channel `Assets` directory; paths and traversal are rejected. Fonts resolve to installed Windows Arial/Calibri or Linux DejaVu and fall back safely. Colours use `#RRGGBB`; margins and opacity are bounded.

Templates affect original local graphics, overlays, and branding. Existing generated images become `review` when relevant visual configuration changes and are never silently approved.
