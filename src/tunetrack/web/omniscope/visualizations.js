import { PeakTracker } from './peak-tracker.js';
import { SpectrumVisualizer } from './spectrum-visualizer.js';
import { StereoVisualizer } from './stereo-visualizer.js';
import { GoniometerVisualizer } from './goniometer-visualizer.js';
import { WaveformVisualizer } from './waveform-visualizer.js';
import { SpectrogramVisualizer } from './spectrogram-visualizer.js';
import { LoudnessVisualizer } from './loudness-visualizer.js';

export class Visualizations {
    constructor(canvas, ctx, onThresholdChange) {
        this.canvas = canvas;
        this.ctx = ctx;
        this.peakTracker = new PeakTracker();
        this.spectrumVis = new SpectrumVisualizer(this.peakTracker, onThresholdChange);
        this.stereoVis = new StereoVisualizer();
        this.goniometerVis = new GoniometerVisualizer();
        this.waveformVis = new WaveformVisualizer();
        this.spectrogramVis = new SpectrogramVisualizer();
        this.loudnessVis = new LoudnessVisualizer();
        this.goniometerMode = 'line';
    }
    
    resetView() {
        if (this.loudnessVis) this.loudnessVis.resetView();
        if (this.spectrumVis) this.spectrumVis.resetView();
    }

    reset() {
        this.peakTracker.clearPeaks();
        if (this.loudnessVis) this.loudnessVis.reset();
        if (this.spectrogramVis) this.spectrogramVis.reset();
        if (this.stereoVis) this.stereoVis.reset();
        if (this.goniometerVis) this.goniometerVis.reset();
        if (this.waveformVis) this.waveformVis.reset();
        this.ctx.fillStyle = '#0a0a0a';
        this.ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
    }
    
    // Updated Draw Signature
    draw(analyzer, analyzerL, analyzerR, mode, thresholds, spectrumStyle, slope, isolationBand, mousePos, loudnessData, isPlaying, currentTime, specMinDb, specMaxDb, colors, analyzerMid, analyzerSide, goniAutoGain, goniTrailLength) {
        const width = this.canvas.width / window.devicePixelRatio;
        const height = this.canvas.height / window.devicePixelRatio;
        
        this.ctx.fillStyle = '#0a0a0a';
        this.ctx.fillRect(0, 0, width, height);
        
        if (this.loudnessVis && loudnessData && isPlaying) {
            this.loudnessVis.update(loudnessData, currentTime);
        }

        switch(mode) {
            case 'spectrum':
                this.spectrumVis.draw(this.ctx, analyzer, width, height, thresholds, spectrumStyle, slope, isolationBand, mousePos, colors?.spectrum, analyzerMid, analyzerSide);
                break;
            case 'loudness':
                if (loudnessData) this.loudnessVis.draw(this.ctx, width, height, loudnessData, mousePos, colors?.loudness);
                break;
            case 'stereo':
                this.stereoVis.draw(this.ctx, analyzerL, analyzerR, width, height, colors?.stereo);
                break;
            case 'goniometer':
                // Pass AGC flag and Trail Length
                this.goniometerVis.draw(this.ctx, analyzerL, analyzerR, width, height, colors?.goniometer, goniAutoGain, goniTrailLength);
                break;
            case 'waveform':
                this.waveformVis.draw(this.ctx, analyzerL, analyzerR, width, height, colors?.waveform);
                break;
            case 'spectrogram':
                this.spectrogramVis.draw(this.ctx, analyzer, width, height, specMinDb, specMaxDb, colors?.spectrogram);
                break;
        }
    }

    set goniometerMode(mode) { this.goniometerVis.setMode(mode); }
    get goniometerMode() { return this.goniometerVis.mode; }

    // ... (Keep event handlers) ...
    handleWheel(e, mode) {
        if (mode === 'loudness' && this.loudnessVis) this.loudnessVis.handleWheel(e);
        if (mode === 'spectrum' && this.spectrumVis) this.spectrumVis.handleWheel(e);
    }
    handleMouseDown(e, mode) {
        if (mode === 'loudness' && this.loudnessVis) this.loudnessVis.handleMouseDown(e);
        if (mode === 'spectrum' && this.spectrumVis) this.spectrumVis.handleMouseDown(e);
    }
    handleMouseMove(e, mode) {
        if (mode === 'loudness' && this.loudnessVis) this.loudnessVis.handleMouseMove(e);
        if (mode === 'spectrum' && this.spectrumVis) this.spectrumVis.handleMouseMove(e);
    }
    handleMouseUp(mode) {
        if (this.loudnessVis) this.loudnessVis.handleMouseUp();
        if (this.spectrumVis) this.spectrumVis.handleMouseUp();
    }
}