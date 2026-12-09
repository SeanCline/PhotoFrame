// Stand for the Guition JC8012P4A1 photo frame, landscape.
//
// A flat plate screws to the six threaded inserts on the module's back. The
// electronics box pokes through a cutout. A removable L-shaped leg slides
// into a pocket on the plate and leans the frame back by `tilt`. Without
// the leg, the plate can hang on a wall.
//
// Coordinates: looking at the BACK of the module, with x to the right and y
// down from the top-left corner, as in Guition's spec photo (page 7). Every
// "MEASURE" value is scaled from that photo (about +-2 mm). Check them with
// calipers before printing.
//
// Render: openscad -o plate.stl -D 'part="plate"' stand.scad   (also "leg", "assembly")

part = "assembly";  // "assembly" | "plate" | "leg" | "print" | "module" (frame, for previews)

/* [Module, from the spec sheet] */
module_w = 242.8;   // spec: 242.80 x 158.70 mm
module_h = 158.7;
module_r = 7;       // MEASURE: corner radius
module_t = 12;      // MEASURE: thickness at the edge (assembly view only)

/* [Back of the module, MEASURE] */
insert_x = [14.7, 104.9, 228.1];  // columns of threaded inserts
insert_y = [14.2, 143.4];         // rows
box = [52.4, 34.2, 189.8, 123.9]; // electronics box: x1, y1, x2, y2
box_depth = 10;                   // how far the box sticks out (assembly view only)
port_top = [113.1, 170.9];        // opening in the top edge (SD card): x1, x2
port_left = [50.7, 109.1];        // opening in the left edge (USB-C): y1, y2

/* [Plate] */
plate_t = 4;
plate_inset = 3;      // plate edge inside the module outline, so it can't be seen from the front
plate_r = 10;         // corner radius in plan
edge_r = 2.5;         // rounding of the back edges
cut_clear = 2;        // clearance around the box and openings
cut_r = 4;            // corner radius of the cutout

/* [Screws: M3 countersunk (ISO 10642 / DIN 7991) assumed, MEASURE thread] */
// Countersunk so heads sit flush: the leg's tongue slides over the
// middle bottom screw. M3 x 6 should do if the inserts are 3 mm or more
// deep, but check.
screw_d = 3.4;        // clearance hole
head_d = 6.4;         // countersink diameter at the back face (90 degrees)

/* [Leg] */
tilt = 15;            // lean back from vertical, degrees
foot_len = 100;       // how far the foot reaches back along the table
leg_w = 40;           // width of tongue and foot
tongue_t = 5;
tongue_len = 18;
pocket_gap = 8;       // plate below the pocket, where the leg's brace rests
foot_t = 6;
fit = 0.3;            // clearance per side in the pocket
pocket_wall = 3;
pocket_roof = 2.5;
leg_x = 0;            // leg centre, mm right of the module centre (back view)

$fn = 48;

W = module_w;
H = module_h;
// back-view (x right, y down) -> model XY, origin at module centre
function P(x, y) = [x - W / 2, H / 2 - y];

plate_w = W - 2 * plate_inset;
plate_h = H - 2 * plate_inset;
plate_bottom = -H / 2 + plate_inset;   // model Y of the plate's bottom edge
pocket_start = plate_bottom + pocket_gap;
pocket_top = pocket_start + tongue_len + fit;
assert(pocket_top + pocket_wall <= P(0, box[3] + cut_clear)[1],
       "leg pocket runs into the box cutout: shorten tongue_len");

// ---- plate ----

module rounded_rect(w, h, r) {
    offset(r = r) square([w - 2 * r, h - 2 * r], center = true);
}

// Flat on the frame side (z = 0), rounded along the back edges.
module rounded_slab(w, h, t, r, e) {
    hull() for (sx = [-1, 1], sy = [-1, 1])
        translate([sx * (w / 2 - r), sy * (h / 2 - r), 0])
            rotate_extrude($fn = 64) intersection() {
                square([r, t]);
                union() {
                    square([r - e, t]);
                    square([r, t - e]);
                    translate([r - e, t - e]) circle(e);
                }
            }
}

module cutout_2d() {
    c = cut_clear;
    offset(r = cut_r) offset(delta = -cut_r) union() {
        // box
        translate(P(box[0] - c, box[3] + c)) square([box[2] - box[0] + 2 * c, box[3] - box[1] + 2 * c]);
        // SD opening: from the box up past the top edge
        translate(P(port_top[0] - c, box[1])) square([port_top[1] - port_top[0] + 2 * c, box[1] + 10]);
        // USB-C opening: from the box left past the left edge
        translate(P(-10, port_left[1] + c)) square([box[0] + 10, port_left[1] - port_left[0] + 2 * c]);
    }
}

module pocket_shell() {
    inner_w = leg_w + 2 * fit;
    inner_t = tongue_t + 2 * fit;
    outer_w = inner_w + 2 * pocket_wall;
    len = pocket_top + pocket_wall - pocket_start;
    difference() {
        translate([leg_x - outer_w / 2, pocket_start, plate_t - 0.01])
            cube([outer_w, len, inner_t + pocket_roof]);
        // channel, open at the bottom
        translate([leg_x - inner_w / 2, pocket_start - 1, plate_t - 0.02])
            cube([inner_w, pocket_top - pocket_start + 1, inner_t]);
    }
}

module plate() {
    difference() {
        union() {
            rounded_slab(plate_w, plate_h, plate_t, plate_r, edge_r);
            pocket_shell();
        }
        translate([0, 0, -1]) linear_extrude(plate_t + 2) cutout_2d();
        for (x = insert_x, y = insert_y) translate([each P(x, y), 0]) {
            translate([0, 0, -1]) cylinder(d = screw_d, h = 50);
            translate([0, 0, plate_t - (head_d - screw_d) / 2])
                cylinder(d1 = screw_d, d2 = head_d, h = (head_d - screw_d) / 2 + 0.01);
            // through anything above the plate (the pocket roof), so a
            // screwdriver reaches a screw under the leg
            translate([0, 0, plate_t]) cylinder(d = head_d + 1, h = 50);
        }
    }
}

// ---- leg ----
// Drawn in the plate's YZ plane (Y up the frame, Z away from its back) and
// extruded along X. The frame stands on the bottom edge of its back face,
// (Y, Z) = (-H/2, 0). The table runs back from there at `tilt` to the plate.

ta = [sin(tilt), cos(tilt)];    // along the table, away from the frame
tn = [cos(tilt), -sin(tilt)];   // table normal, up
E = [-H / 2, 0];

module leg_2d() {
    z0 = plate_t + fit;  // tongue face against the plate
    s0 = (plate_t + fit) / cos(tilt);  // where the table line clears the plate
    tongue = [[plate_bottom - 2, z0], [pocket_top - fit, z0],
              [pocket_top - fit, z0 + tongue_t], [plate_bottom - 2, z0 + tongue_t]];
    function at(s, h) = E + s * ta + h * tn;
    foot = [at(s0, 0), at(foot_len, 0), at(foot_len, foot_t), at(s0, foot_t)];
    intersection() {
        union() {
            polygon(tongue);
            // rounded far end of the foot
            hull() {
                polygon(foot);
                translate(at(foot_len, foot_t / 2)) circle(d = foot_t);
            }
            // brace joining tongue and foot, below the pocket
            hull() {
                polygon([tongue[0], [pocket_start - 1, z0], [pocket_start - 1, z0 + tongue_t], tongue[3]]);
                polygon([at(s0, 0), at(s0 + 25, 0), at(s0 + 25, foot_t), at(s0, foot_t)]);
            }
        }
        // nothing below the table, nothing into the plate or the frame
        translate(E) rotate(-tilt) translate([-500, 0]) square([1000, 1000]);
        translate([-500, z0]) square([1000, 1000]);
    }
}

// leg_2d minus where the pocket's roof sits
module leg_profile() {
    difference() {
        leg_2d();
        roof_top = plate_t + tongue_t + 2 * fit + pocket_roof;
        translate([pocket_start - fit, plate_t + fit + tongue_t])
            square([1000, roof_top + fit - (plate_t + fit + tongue_t)]);
    }
}

module leg() {
    // profile in YZ, width along X
    translate([leg_x - leg_w / 2, 0, 0]) rotate([90, 0, 90])
        linear_extrude(leg_w) leg_profile();
}

// ---- views ----

module module_body() {
    union() {
        translate([0, 0, -module_t]) linear_extrude(module_t) rounded_rect(W, H, module_r);
        translate([each P(box[0], box[3]), 0])
            cube([box[2] - box[0], box[3] - box[1], box_depth]);
    }
}

// Standing on the table (z = 0), screen facing +Y, top leaning back toward
// -Y. Model +Z (the back) must end up pointing back and down, model +Y up
// and back: a rotation of 90 + tilt about X.
module standing() {
    rotate([90 + tilt, 0, 0]) translate([0, H / 2, 0]) children();
}

if (part == "assembly") {
    standing() {
        %module_body();
        color("tan") plate();
        color("sienna") leg();
    }
} else if (part == "module") {
    standing() module_body();
} else if (part == "collide") {
    // must render empty: leg against plate and frame, fully inserted
    standing() intersection() {
        leg();
        union() { plate(); module_body(); }
    }
} else if (part == "plate_standing") {
    standing() plate();
} else if (part == "leg_standing") {
    standing() leg();
} else if (part == "plate") {
    plate();
} else if (part == "leg") {
    // flat on its side for printing: layers run along the profile
    rotate([0, -90, 0]) translate([-leg_x + leg_w / 2, 0, 0]) leg();
} else if (part == "print") {
    plate();
    translate([0, -H / 2 - 30, 0]) rotate([0, -90, 0]) translate([-leg_x + leg_w / 2, 0, 0]) leg();
}
