#[no_mangle]
pub unsafe extern "C" fn kobj_ns_type_is_valid(type_: u32) -> bool {
    if type_ <= 0 || type_ >= 2 {
        return false;
    }
    true
}
