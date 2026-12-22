const PRIME64_1: u64 = 11400714785074694791;
const PRIME64_2: u64 = 14029467366897019727;
const PRIME64_4: u64 = 9650029242287828579;

fn xxh64_round(acc: u64, input: u64) -> u64 {
    let mut acc = acc.wrapping_add(input.wrapping_mul(PRIME64_2));
    acc = (acc << 31) | (acc >> (64 - 31));
    acc = acc.wrapping_mul(PRIME64_1);
    acc
}

#[no_mangle]
pub unsafe extern "C" fn xxh64_merge_round(acc: u64, val: u64) -> u64 {
    let val = xxh64_round(0, val);
    let mut acc = acc ^ val;
    acc = acc.wrapping_mul(PRIME64_1).wrapping_add(PRIME64_4);
    acc
}
