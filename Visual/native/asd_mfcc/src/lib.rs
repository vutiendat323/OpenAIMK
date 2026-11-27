//! Light-ASD's MFCC features: the steps of python_speech_features 0.6 `mfcc` (the model
//! manifest's library) for one 1.0 s window. The mel filterbank, DCT basis and lifter come from
//! Python (`light_asd._mfcc_tables`, built with the library itself); this does the per-window
//! arithmetic: pad, pre-emphasis, framing, power spectrum, filterbank, log, DCT, lifter, energy.
//! The GIL is released while it computes.
use std::sync::{Arc, OnceLock};

use numpy::PyArray2;
use numpy::{PyArray1, PyArrayMethods, PyReadonlyArray1, PyReadonlyArray2, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use realfft::{RealFftPlanner, RealToComplex};

const PAD: usize = 240;
const FRAME_LEN: usize = 400;
const FRAME_STEP: usize = 160;
const NFFT: usize = 512;
const PREEMPH: f64 = 0.97;

fn plan() -> Arc<dyn RealToComplex<f64>> {
    static PLAN: OnceLock<Arc<dyn RealToComplex<f64>>> = OnceLock::new();
    PLAN.get_or_init(|| RealFftPlanner::<f64>::new().plan_fft_forward(NFFT))
        .clone()
}

fn compute(pcm: &[i16], fb: &[f64], nfilt: usize, dct: &[f64], lift: &[f64]) -> Vec<f32> {
    let nbins = NFFT / 2 + 1;
    let ncep = lift.len();
    // Each triangular filter's non-zero bins: the zeros add nothing to its sum.
    let spans: Vec<(usize, usize)> = fb
        .chunks_exact(nbins)
        .map(|row| match row.iter().position(|&w| w != 0.0) {
            Some(lo) => (
                lo,
                nbins - row.iter().rev().position(|&w| w != 0.0).unwrap(),
            ),
            None => (0, 0),
        })
        .collect();
    let n = pcm.len() + PAD;
    let frames = if n <= FRAME_LEN {
        1
    } else {
        1 + (n - FRAME_LEN).div_ceil(FRAME_STEP)
    };
    let mut emph = vec![0.0f64; ((frames - 1) * FRAME_STEP + FRAME_LEN).max(n)];
    let sample = |i: usize| if i < pcm.len() { pcm[i] as f64 } else { 0.0 };
    emph[0] = sample(0);
    for (i, e) in emph.iter_mut().enumerate().take(n).skip(1) {
        *e = sample(i) - PREEMPH * sample(i - 1);
    }
    let fft = plan();
    let mut input = fft.make_input_vec();
    let mut spectrum = fft.make_output_vec();
    let mut scratch = fft.make_scratch_vec();
    let mut pspec = vec![0.0f64; nbins];
    let mut logmel = vec![0.0f64; nfilt];
    let mut out = vec![0.0f32; frames * ncep];
    for f in 0..frames {
        let start = f * FRAME_STEP;
        input[..FRAME_LEN].copy_from_slice(&emph[start..start + FRAME_LEN]);
        input[FRAME_LEN..].fill(0.0);
        fft.process_with_scratch(&mut input, &mut spectrum, &mut scratch)
            .expect("fft sizes");
        let mut energy = 0.0;
        for (p, c) in pspec.iter_mut().zip(&spectrum) {
            *p = (c.re * c.re + c.im * c.im) / NFFT as f64;
            energy += *p;
        }
        if energy == 0.0 {
            energy = f64::EPSILON;
        }
        for (m, &(lo, hi)) in spans.iter().enumerate() {
            let row = &fb[m * nbins..(m + 1) * nbins];
            let e: f64 = (lo..hi).map(|k| row[k] * pspec[k]).sum();
            logmel[m] = if e == 0.0 { f64::EPSILON } else { e }.ln();
        }
        for c in 0..ncep {
            let v: f64 = (0..nfilt).map(|m| logmel[m] * dct[m * ncep + c]).sum();
            out[f * ncep + c] = (lift[c] * v) as f32;
        }
        out[f * ncep] = energy.ln() as f32;
    }
    out
}

#[pyfunction]
fn mfcc<'py>(
    py: Python<'py>,
    pcm16: PyReadonlyArray1<'py, i16>,
    fb: PyReadonlyArray2<'py, f64>,
    dct: PyReadonlyArray2<'py, f64>,
    lift: PyReadonlyArray1<'py, f64>,
) -> PyResult<Bound<'py, PyArray2<f32>>> {
    let (nfilt, nbins) = (fb.shape()[0], fb.shape()[1]);
    let ncep = dct.shape()[1];
    if nbins != NFFT / 2 + 1 || dct.shape()[0] != nfilt || lift.len() != ncep || pcm16.len() == 0 {
        return Err(PyValueError::new_err(
            "pcm, filterbank, DCT and lifter shapes do not agree",
        ));
    }
    let (pcm, fbv, dctv, liftv) = (
        pcm16.as_slice()?,
        fb.as_slice()?,
        dct.as_slice()?,
        lift.as_slice()?,
    );
    let out = py.allow_threads(|| compute(pcm, fbv, nfilt, dctv, liftv));
    let rows = out.len() / ncep;
    PyArray1::from_vec(py, out).reshape([rows, ncep])
}

#[pymodule]
fn asd_mfcc(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(mfcc, m)?)
}
