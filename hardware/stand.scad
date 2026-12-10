// One-piece stand for the Guition JC8012P4A1 photo frame, landscape.
//
// A flat plate screws to the six threaded inserts on the module's back, with
// a cutout for the electronics box. A full-width sheet sweeps from the plate
// down to the table, like a fillet between them. The frame stands on its
// bottom edge, leaning back `tilt` degrees.
//
// Back-of-module positions are scaled from the rear photo in Guition's spec
// sheet (about +-2 mm), in mm from the top-left corner as seen from behind.
// MEASURE them with calipers before printing.
//
// openscad -o stand.stl -D 'part="print"' stand.scad
// Prints face down. The 45-degree wedge under the sweep makes it self-
// supporting except where the sweep crosses the box cutout: slice with
// supports on the build plate only, which puts them there and nowhere else.

part = "stand";  // stand (as it stands) | print | frame (module, for previews) | check (must be empty)

W = 242.8;  H = 158.7;              // module outline, spec sheet
// Corner inserts: 212.9 x 128.8 apart and centred, as in a third-party stand
// made for this module (Guition_P4_10inch_Screen_Stand.stl), which agreed with
// the photo to 0.5 mm. That stand uses only the corners, so the middle pair
// is still from the photo alone.
inserts_x = [14.95, 104.9, 227.85]; // MEASURE the middle one
inserts_y = [14.95, 143.75];
box = [52.4, 34.2, 189.8, 123.9];   // MEASURE electronics box: left, top, right, bottom
box_depth = 10;                     // MEASURE how far the box sticks out

t = 6;          // sheet thickness
tilt = 15;      // lean back from vertical
sweep = 133;    // the sweep meets the plate this far up the frame, and the table this far behind it
inset = 3;      // plate edge inside the module outline
clear = 2;      // around the box
fillet = 4;     // radius where the wedge under the sweep meets the plate
screw_d = 3.4;  head_d = 6.4;       // M3 countersunk (MEASURE thread)

$fs = $preview ? .5 : .1;
$fa = $preview ? .5 : .1;

function P(x, y) = [x - W / 2, H / 2 - y];  // back-view mm -> plate coordinates

// Plate coordinates: XY on the module's back, origin at its centre, +Z away
// from it. Standing: the bottom edge on the table at the origin, screen
// facing +Y, leaning back toward -Y.
module standing() rotate([90 + tilt, 0, 0]) translate([0, H / 2, 0]) children();

module plate() linear_extrude(t)
    offset(r = 10) square([W - 2 * inset - 20, H - 2 * inset - 20], center = true);

// Fillet in the side view (Y back-negative, Z up): an arc of thickness t
// tangent to the frame's back and to the table, `sweep` from the bottom edge
// along each.
module sweep() {
    R = sweep * tan((90 - tilt) / 2);        // outer radius
    C = [-(sweep * sin(tilt) + R * cos(tilt)), R];
    F = C + R * [cos(tilt), sin(tilt)];      // where it meets the frame's back
    rotate([90, 0, 90]) linear_extrude(W - 2 * inset, center = true) {
        intersection() {
            translate(C) difference() { circle(R); circle(R - t); }
            // the part between the two tangent points, facing the bottom edge
            polygon([C, C + 2 * R * [0, -1], C + 2 * R * [1, -1], C + 2 * R * [cos(tilt), sin(tilt)]]);
        }
        // Printed face down, the sweep leaves the plate almost flat and would
        // need support until it turns 45 degrees. A 45-degree wedge fills
        // under it to that point. Drawn with x along the plate toward the
        // bottom edge and y away from the frame.
        translate(F) rotate(tilt - 90) mirror([0, 1]) {
            difference() {
                polygon([[0, 0], [R * (sqrt(2) - 1), 0], R * [sin(45), 1 - cos(45)]]);
                translate([0, R]) circle(R - t / 2);  // overlaps the sheet, so the two fuse
            }
            // Round the corner where the wedge meets the plate. The curve runs
            // from flat on the plate to 45 degrees, so it needs no support.
            V = [R * (sqrt(2) - 1) + t, t];
            d = fillet / tan(22.5);              // corner to each tangent point
            difference() {
                polygon([V - [1, 1], V + [d, 0], V + d * [cos(45), sin(45)]]);
                translate(V + [d, fillet]) circle(fillet);
            }
        }
    }
}

module cutters() {
    // box: through the plate, and through the sweep where it passes close
    translate([0, 0, -1]) linear_extrude(box_depth + clear + 1)
        offset(r = 3) offset(delta = clear - 3)
            translate(P(box[0], box[3])) square([box[2] - box[0], box[3] - box[1]]);
    for (x = inserts_x, y = inserts_y) translate([each P(x, y), 0]) {
        translate([0, 0, -1]) cylinder(d = screw_d, h = t + 2);
        translate([0, 0, t - (head_d - screw_d) / 2]) cylinder(d1 = screw_d, d2 = head_d, h = (head_d - screw_d) / 2 + 0.01);
        translate([0, 0, t + 0.01]) cylinder(d = 9, h = 300);  // screwdriver access through the sweep
    }
}

module stand() difference() {
    union() { standing() plate(); sweep(); }
    standing() cutters();
}

module frame() standing() {
    translate([0, 0, -12]) linear_extrude(12) offset(r = 7) square([W - 14, H - 14], center = true);
    translate([each P(box[0], box[3]), 0]) cube([box[2] - box[0], box[3] - box[1], box_depth]);
}

assert(sweep > H - box[1] + clear && sweep < H - inserts_y[0] - head_d,
       "the sweep must meet the plate between the box and the top screws");

if (part == "stand") stand();
if (part == "print") translate([0, -H / 2, 0]) rotate([-(90 + tilt), 0, 0]) stand();
if (part == "frame") frame();
if (part == "check") intersection() { stand(); translate([0, 0.01, 0]) frame(); }
