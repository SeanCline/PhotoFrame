// Stand for the Guition JC8012P4A1 photo frame, landscape. One piece.
//
// A flat plate of uniform thickness screws to the six threaded inserts on
// the module's back, with a cutout in the centre for the electronics box.
// A full-width leg of the same sheet leaves the plate tangentially just
// above the box and sweeps down to meet the table tangentially, like a
// fillet between frame and table. The frame stands on its bottom edge,
// leaning back `tilt` degrees.
//
// Where the sweep passes close to the frame it gets a window for the box
// and screwdriver holes over the screws behind it.
//
// Coordinates: looking at the BACK of the module, with x to the right and y
// down from the top-left corner, as in Guition's spec photo (page 7). Every
// "MEASURE" value is scaled from that photo (about +-2 mm). Check them with
// calipers before printing.
//
// Export: openscad -o stand.stl -D 'part="print"' stand.scad
// Print on its side (as "print" lays it): the curve then needs no supports.

part = "assembly";  // assembly | stand | print | collide | module | stand_standing

/* [Module, from the spec sheet] */
module_w = 242.8;   // spec: 242.80 x 158.70 mm
module_h = 158.7;
module_r = 7;       // MEASURE: corner radius
module_t = 12;      // MEASURE: thickness at the edge (previews only)

/* [Back of the module, MEASURE] */
insert_x = [14.7, 104.9, 228.1];  // columns of threaded inserts
insert_y = [14.2, 143.4];         // rows
box = [52.4, 34.2, 189.8, 123.9]; // electronics box: x1, y1, x2, y2
box_depth = 10;                   // MEASURE: how far the box sticks out
port_top = [113.1, 170.9];        // opening in the top edge (SD card): x1, x2
port_left = [50.7, 109.1];        // opening in the left edge (USB-C): y1, y2
// The plate covers the SD and USB-C openings unless this is on. Turn it on
// if a USB-C plug or the card doesn't fit under the plate.
port_notches = false;

/* [Stand] */
t = 4;                // sheet thickness, plate and leg alike
plate_inset = 3;      // plate edge inside the module outline, so it can't be seen from the front
plate_r = 10;         // plate corner radius
tilt = 15;            // lean back from vertical, degrees
join = 130;           // where the leg leaves the plate, mm up from the frame's
                      // bottom edge: between the box top and the top screws
cut_clear = 2;        // clearance around the box and openings
cut_r = 4;            // corner radius of cutouts

/* [Screws: M3 countersunk assumed, MEASURE thread] */
screw_d = 3.4;        // clearance hole
head_d = 6.4;         // countersink diameter (90 degrees)
access_d = 9;         // screwdriver holes through the leg

$fn = 64;

W = module_w;
H = module_h;
// back-view (x right, y down) -> model XY, origin at module centre
function P(x, y) = [x - W / 2, H / 2 - y];

plate_w = W - 2 * plate_inset;
plate_h = H - 2 * plate_inset;

assert(join > H - box[1] + cut_clear && join < H - insert_y[0] - head_d,
       "join must sit between the box top and the top row of screws");

// ---- plate ----

module rounded_rect(w, h, r) {
    offset(r = r) square([w - 2 * r, h - 2 * r], center = true);
}

module box_2d() {
    c = cut_clear;
    offset(r = cut_r) offset(delta = -cut_r)
        translate(P(box[0] - c, box[3] + c)) square([box[2] - box[0] + 2 * c, box[3] - box[1] + 2 * c]);
}

module ports_2d() {
    c = cut_clear;
    offset(r = cut_r) offset(delta = -cut_r) union() {
        translate(P(port_top[0] - c, box[1] + cut_r)) square([port_top[1] - port_top[0] + 2 * c, box[1] + 10]);
        translate(P(-10, port_left[1] + c)) square([box[0] + 10 + cut_r, port_left[1] - port_left[0] + 2 * c]);
    }
}

module plate() {
    difference() {
        linear_extrude(t) rounded_rect(plate_w, plate_h, plate_r);
        translate([0, 0, -1]) linear_extrude(t + 2) {
            box_2d();
            if (port_notches) ports_2d();
        }
        for (x = insert_x, y = insert_y) translate([each P(x, y), 0]) {
            translate([0, 0, -1]) cylinder(d = screw_d, h = t + 2);
            translate([0, 0, t - (head_d - screw_d) / 2])
                cylinder(d1 = screw_d, d2 = head_d, h = (head_d - screw_d) / 2 + 0.01);
        }
    }
}

// ---- leg ----
// Profile in the plate's (Y, Z) plane: Y up the frame, Z away from its back.
// The frame stands on the bottom edge of its back face, E = (-H/2, 0); the
// table runs back from E at `tilt` to the plate. The leg's centreline is an
// arc tangent to the plate's centreline (Z = t/2) and to the table raised by
// t/2: a fillet in the 90 - tilt degree wedge between them.

ta = [sin(tilt), cos(tilt)];    // along the table, away from the frame
tn = [cos(tilt), -sin(tilt)];   // table normal, up
E = [-H / 2, 0];
// wedge vertex: plate centreline meets table centreline
vs = (t / 2) * (1 + sin(tilt)) / cos(tilt);
V = E + (t / 2) * tn + vs * ta;
d_tan = (-H / 2 + join) - V[0];          // vertex to both tangent points
r_leg = d_tan * tan((90 - tilt) / 2);    // fillet radius (centreline)
C = [-H / 2 + join, t / 2 + r_leg];      // arc centre
foot = V + d_tan * ta;                   // where the leg meets the table

function arc_pt(rad, ang) = C + rad * [cos(ang), sin(ang)];

module leg_2d() {
    a0 = 180 - tilt;   // at the table
    a1 = 270;          // at the plate
    n = 96;
    polygon(concat(
        [for (i = [0:n]) arc_pt(r_leg + t / 2, a0 + (a1 - a0) * i / n)],
        [for (i = [n:-1:0]) arc_pt(r_leg - t / 2, a0 + (a1 - a0) * i / n)]));
    translate(foot) circle(d = t);  // rounded end on the table (foot is already on the centreline)
}

module leg() {
    difference() {
        translate([-plate_w / 2, 0, 0]) rotate([90, 0, 90]) linear_extrude(plate_w) leg_2d();
        // the box pokes through where the sweep passes close to it
        translate([0, 0, -1]) linear_extrude(box_depth + cut_clear + 1) box_2d();
        if (port_notches) translate([0, 0, -1]) linear_extrude(box_depth + cut_clear + 1) ports_2d();
        // screwdriver access to screws behind the sweep
        for (x = insert_x, y = insert_y) translate([each P(x, y), t + 0.01])
            cylinder(d = access_d, h = 400);
    }
}

module stand() {
    plate();
    leg();
}

// ---- views ----

module module_body() {
    translate([0, 0, -module_t]) linear_extrude(module_t) rounded_rect(W, H, module_r);
    translate([each P(box[0], box[3]), 0]) cube([box[2] - box[0], box[3] - box[1], box_depth]);
}

// Standing on the table (z = 0), screen facing +Y, top leaning back toward
// -Y: model +Z (the back) points back and down, model +Y up and back.
module standing() {
    rotate([90 + tilt, 0, 0]) translate([0, H / 2, 0]) children();
}

echo(str("leg radius ", r_leg, " mm; foot reaches ", d_tan + vs, " mm behind the frame"));

if (part == "assembly") {
    standing() { %module_body(); color("tan") stand(); }
} else if (part == "stand") {
    stand();
} else if (part == "print") {
    // on its side: the profile lies flat, the width becomes the height
    translate([0, 0, plate_w / 2]) rotate([0, -90, 0]) stand();
} else if (part == "collide") {
    // must render empty; the frame is moved 0.01 mm off so the plate's
    // face resting on it doesn't count as an overlap
    standing() intersection() { stand(); translate([0, 0, -0.01]) module_body(); }
} else if (part == "module") {
    standing() module_body();
} else if (part == "stand_standing") {
    standing() stand();
}
