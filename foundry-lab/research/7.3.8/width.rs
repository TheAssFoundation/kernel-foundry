use std::collections::BTreeSet;
unsafe extern "C" {
    fn original_num_digits(v: i32) -> i32;
    fn num_digits(v: i32) -> i32;
    fn fix_digits(v: i32) -> i32;
}
#[inline(never)]
fn signed_checked(x:i32) -> i32 {
    1 + i32::from(x < 0) + x.wrapping_abs().checked_ilog10().unwrap_or(0) as i32
}
#[inline(never)]
fn unsigned_checked(x:i32) -> i32 {
    1 + i32::from(x < 0) + (x.wrapping_abs() as u32).checked_ilog10().unwrap_or(0) as i32
}
#[inline(never)]
fn explicit_parity(x:i32) -> i32 {
    if x == i32::MIN { return 2; }
    1 + i32::from(x < 0) + x.unsigned_abs().max(1).ilog10() as i32
}
fn oracle(x:i32) -> i32 {
    let n = i64::from(x).abs();
    let w = match n {
        0..=9=>1, 10..=99=>2, 100..=999=>3, 1000..=9999=>4,
        10000..=99999=>5, 100000..=999999=>6, 1000000..=9999999=>7,
        10000000..=99999999=>8, 100000000..=999999999=>9, _=>10
    };
    w + i32::from(x<0)
}
#[inline(never)]
fn check(v:i32, print:bool) -> bool {
    let actual = unsafe { [original_num_digits(v), num_digits(v), fix_digits(v),
        signed_checked(v), unsigned_checked(v), explicit_parity(v)] };
    let width=oracle(v);
    let parity=if v == i32::MIN {2} else {width};
    assert_eq!(actual,[parity,parity,width,parity,width,parity],"v={v}");
    if print {println!("{v} {actual:?} decimal={width}");}
    actual[0] != actual[2]
}
fn main(){
    let pins=[i32::MIN,i32::MIN+1,-10,-9,-1,0,9,10,i32::MAX];
    let mut cases=BTreeSet::from(pins);
    cases.extend(-1..=8192);
    for e in 0..=9 {
        for sign in [-1,1] {
            let n=sign*10_i32.pow(e);
            cases.extend(n-1..=n+1);
        }
    }
    println!("v [C, Rust parity, Rust corrected, signed checked, unsigned checked, explicit parity]");
    for &n in &cases {
        assert_eq!(oracle(n) as usize,n.to_string().len());
        check(n,pins.contains(&n));
    }
    println!("decimal strings={} PASS", cases.len());
    assert_eq!(0u32.checked_ilog10(),None);
    let hook=std::panic::take_hook();
    std::panic::set_hook(Box::new(|_| {}));
    let rejects_zero=std::panic::catch_unwind(||std::hint::black_box(0u32).ilog10()).is_err();
    std::panic::set_hook(hook);
    assert!(rejects_zero);
    println!("expected negative control: unsigned ilog10 without zero guard rejected 0");
    let mut count=0u64;
    let mut differences=0u64;
    for bits in 0..(1u64<<32) {
        let v=bits as u32 as i32;
        if check(v,false) { assert_eq!(v,i32::MIN); differences+=1; }
        count+=1;
        if count % (1<<30)==0 { println!("checked {count}"); }
    }
    assert_eq!((count,differences),(1u64<<32,1));
    println!("PASS {count} inputs. Contract exceptions in legacy C/parity = {differences} at INT_MIN. Unexpected results = 0.");
}
