// One-piece stand for the Guition JC8012P4A1 photo frame, landscape.
//
// A flat plate screws to the six threaded standoffs on the module's back,
// around a wide opening that leaves room to plug cables into the electronics
// box with the stand on. A sheet sweeps from the plate down to the table, like
// a fillet between them, narrowing toward the back. The frame stands on its
// bottom edge, leaning back `tilt` degrees.
//
// Back-of-module positions are in mm from the top-left corner as seen from
// behind, checked against the module.
//
// openscad -o stand.stl -D 'part="print"' stand.scad
// Prints face down. The 45-degree wedge under the sweep makes it self-
// supporting except where the sweep crosses the box cutout: slice with
// supports on the build plate only, which puts them there and nowhere else.

part = "stand";  // stand (as it stands) | print | frame (module, for previews) | check (must be empty)

W = 242.8;  H = 158.7;              // module outline, spec sheet
// Corners from a third-party stand made for this module
// (Guition_P4_10inch_Screen_Stand.stl), middle pair from the spec-sheet photo.
inserts_x = [14.95, 104.9, 227.85];
inserts_y = [14.95, 143.75];
standoff_d = 7.5;  standoff_h = 4.5;  // the inserts stand proud of the back on these
// From the vendor's structure drawing (JC8012P4A1.pdf).
box = [51.5, 32.6, 189.9, 126.1];   // electronics box: left, top, right, bottom
box_depth = 15.5;                   // how far the box sticks out of the back

t = 6;          // sheet thickness
tilt = 15;      // lean back from vertical
sweep = 133;    // the sweep meets the plate this far up the frame, and the table this far behind it
inset = 3;      // plate edge inside the module outline
clear = 5;      // between the box and the sweep behind it
gap = 20;       // around the box, for fingers and plugs; widens by t through the plate
foot = 100;     // width of the sweep where it meets the table
fillet = 4;     // radius where the sweep and its wedge meet the plate
corner = 20;    // radius of the opening's corners in the sweep, where the load turns into the plate
arch = 12;      // the same corners under the sweep, beside the box
screw_d = 2.9;  // M2.5 button head, which bears on a flat boss: no countersink
floor = 3;      // under the screw head, past the standoff pocket
boss_d = 14;    // thickens the plate around each screw, and keeps it in the opening

pocket_d = standoff_d + .8;
pocket_h = standoff_h + .3;  // deeper than the standoff, so the plate bottoms on the back
boss_h = pocket_h + floor;
R = sweep * tan((90 - tilt) / 2);  // outer radius of the sweep

$fs = $preview ? .5 : .1;
$fa = $preview ? .5 : .1;

function P(x, y) = [x - W / 2, H / 2 - y];  // back-view mm -> plate coordinates

// Plate coordinates: XY on the module's back, origin at its centre, +Z away
// from it. Standing: the bottom edge on the table at the origin, screen
// facing +Y, leaning back toward -Y.
module standing() rotate([90 + tilt, 0, 0]) translate([0, H / 2, 0]) children();

module plate() {
    linear_extrude(t) offset(r = 10) square([W - 2 * inset - 20, H - 2 * inset - 20], center = true);
    for (x = inserts_x, y = inserts_y) translate([each P(x, y), 0]) boss();
}

// A cove into the plate and a rounded top edge. The cove spills into the
// opening at the middle screws, where the opening's cut takes it off again.
module boss(cove = 2, round = 1) rotate_extrude() difference() {
    intersection() {
        union() {
            square([boss_d / 2 + cove, t + cove]);
            offset(r = round) offset(delta = -round) translate([-5, 0]) square([boss_d / 2 + 5, boss_h]);
        }
        square(99);
    }
    translate([boss_d / 2 + cove, t + cove]) circle(cove);
}

module around_box(d) offset(r = 3) offset(delta = d - 3)
    translate(P(box[0], box[3])) square([box[2] - box[0], box[3] - box[1]]);

// Narrows the sweep with distance from the frame's back, not along its length:
// the sweep hugs the back for a while after leaving the plate, and has to stay
// full width there, where only its outer edges get past the box opening.
// The end is rounded into the sides, leaving a short straight edge to stand on.
module taper(end_r = 40) {
    far = sweep * cos(tilt);  // where the sweep meets the table
    k = (W - 2 * inset - foot) / 2 / far;
    function hw(z) = foot / 2 + k * (far - z);  // half width
    rotate([90, 0, 0]) linear_extrude(H * 3, center = true)
        offset(r = -fillet) offset(delta = fillet) {  // a cove down each side onto the plate
            offset(r = end_r) offset(delta = -end_r)
                polygon([[-hw(-99), -99], [hw(-99), -99], [hw(far), far], [-hw(far), far]]);
            translate([-W, -99]) square([2 * W, 99 + t]);
        }
}

// Fillet in the side view (Y back-negative, Z up): an arc of thickness t
// tangent to the frame's back and to the table, `sweep` from the bottom edge
// along each.
module sweep() {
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
    // The opening: bevelled through the plate so a plug can come in at an
    // angle, then a tunnel under the sweep where it passes close to the box.
    x0 = P(box[0], 0)[0] - gap - t;  x1 = P(box[2], 0)[0] + gap + t;
    top = P(0, box[1])[1] + gap + t;
    roof = box_depth + clear;
    // The tunnel alone would leave the sweep a knife edge where it breaks
    // through, so the window goes a little further down and squares it off.
    window = sweep - H / 2 - sqrt(pow(R - t, 2) - pow(R - roof, 2)) - 4;
    difference() {
        union() {
            hull() {
                translate([0, 0, -1]) linear_extrude(.01) around_box(gap - 1);
                translate([0, 0, t]) linear_extrude(.01) around_box(gap + t);
            }
            translate([0, top, 0]) rotate([90, 0, 0]) linear_extrude(box[3] - box[1] + 2 * (gap + t)) intersection() {
                offset(r = arch) offset(delta = -arch) translate([x0, -99]) square([x1 - x0, 99 + roof]);
                translate([x0, t]) square([x1 - x0, 99]);  // leaves the bevel through the plate alone
            }
            translate([0, 0, t]) linear_extrude(99) offset(r = corner) offset(delta = -corner)
                translate([x0, window]) square([x1 - x0, top - window]);
        }
        for (x = inserts_x, y = inserts_y) translate([each P(x, y), 0]) cylinder(d = boss_d, h = 99, center = true);
    }
    for (x = inserts_x, y = inserts_y) translate([each P(x, y), 0]) {
        translate([0, 0, -1]) cylinder(d = screw_d, h = boss_h + 2);
        translate([0, 0, -1]) cylinder(d = pocket_d, h = pocket_h + 1);
        translate([0, 0, boss_h + .01]) cylinder(d = 9, h = 300);  // screwdriver access through the sweep
    }
}

module stand() difference() {
    union() { standing() plate(); intersection() { sweep(); standing() taper(); } }
    standing() cutters();
}

module frame() standing() {
    translate([0, 0, -12]) linear_extrude(12) offset(r = 7) square([W - 14, H - 14], center = true);
    translate([each P(box[0], box[3]), 0]) cube([box[2] - box[0], box[3] - box[1], box_depth]);
    for (x = inserts_x, y = inserts_y) translate([each P(x, y), 0]) cylinder(d = standoff_d, h = standoff_h);
}

assert(sweep > H - box[1] + clear && sweep < H - inserts_y[0] - boss_d / 2,
       "the sweep must meet the plate between the box and the top screws");

if (part == "stand") stand();
if (part == "print") translate([0, -H / 2, 0]) rotate([-(90 + tilt), 0, 0]) stand();
if (part == "frame") frame();
if (part == "check") intersection() { stand(); translate([0, 0.01, 0]) frame(); }
