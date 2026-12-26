// --- 1. THE WORKLET CODE (INLINED) ---
const processorCode = `
class LoudnessProcessor extends AudioWorkletProcessor {
    constructor() {
        super();
        
        this.chunkSize = 4096;
        this.samplesCollected = 0;
        
        // Buffers for accumulating blocks
        this.filterLBuffer = new Float32Array(this.chunkSize);
        this.filterRBuffer = new Float32Array(this.chunkSize);
        this.rawLBuffer = new Float32Array(this.chunkSize);
        this.rawRBuffer = new Float32Array(this.chunkSize);
        
        this.resetInternalState();

        // Listen for messages from Main Thread (e.g., "reset")
        this.port.onmessage = (event) => {
            if (event.data === 'reset') {
                this.resetInternalState();
            }
        };
    }

    resetInternalState() {
        this.momentaryBuffer = []; 
        this.shortTermBuffer = [];
        this.integratedBlocks = [];
        
        this.values = {
            momentary: -100,
            shortTerm: -100,
            momentaryMax: -100,
            shortTermMax: -100,
            truePeak: -100,
            truePeakMax: -100,
            integrated: -100
        };
    }

    process(inputs, outputs, parameters) {
        // inputs[0] contains our 4 channels:
        // 0: Filtered L, 1: Filtered R, 2: Raw L, 3: Raw R
        const input = inputs[0];
        if (!input || input.length < 4) return true;

        const fl = input[0];
        const fr = input[1];
        const rl = input[2];
        const rr = input[3];
        const blockSize = fl.length; 

        // Accumulate 128-sample blocks into 4096-sample chunk
        for (let i = 0; i < blockSize; i++) {
            if (this.samplesCollected + i < this.chunkSize) {
                this.filterLBuffer[this.samplesCollected + i] = fl[i];
                this.filterRBuffer[this.samplesCollected + i] = fr[i];
                this.rawLBuffer[this.samplesCollected + i] = rl[i];
                this.rawRBuffer[this.samplesCollected + i] = rr[i];
            }
        }
        
        this.samplesCollected += blockSize;

        if (this.samplesCollected >= this.chunkSize) {
            this.analyzeChunk();
            this.samplesCollected = 0;
            this.port.postMessage(this.values);
        }

        return true;
    }

    analyzeChunk() {
        let sumL = 0;
        let sumR = 0;
        let maxPeak = 0;
        const len = this.chunkSize;

        for (let i = 0; i < len; i++) {
            // LUFS: Sum of Squares on FILTERED data
            const fl = this.filterLBuffer[i];
            const fr = this.filterRBuffer[i];
            sumL += fl * fl;
            sumR += fr * fr;

            // TRUE PEAK: Cubic Interpolation on RAW data
            const rl = this.rawLBuffer[i];
            const rr = this.rawRBuffer[i];
            const absL = Math.abs(rl);
            const absR = Math.abs(rr);
            
            if (absL > maxPeak) maxPeak = absL;
            if (absR > maxPeak) maxPeak = absR;

            // Optimization: Only interpolate if signal is loud enough to matter (> -10dB)
            if (absL > 0.3 && i > 0 && i < len - 2) {
                const tp = this.getInterSamplePeak(this.rawLBuffer, i);
                if (tp > maxPeak) maxPeak = tp;
            }
            if (absR > 0.3 && i > 0 && i < len - 2) {
                const tp = this.getInterSamplePeak(this.rawRBuffer, i);
                if (tp > maxPeak) maxPeak = tp;
            }
        }

        // --- LUFS Calculations ---
        const msL = sumL / len;
        const msR = sumR / len;
        const blockEnergy = { l: msL, r: msR };
        
        this.momentaryBuffer.push(blockEnergy);
        this.shortTermBuffer.push(blockEnergy);
        
        // Windowing based on sampleRate
        // 400ms momentary window
        const momentaryBlocks = Math.ceil(0.4 * sampleRate / this.chunkSize);
        // 3000ms short-term window
        const shortTermBlocks = Math.ceil(3.0 * sampleRate / this.chunkSize);

        if (this.momentaryBuffer.length > momentaryBlocks) this.momentaryBuffer.shift();
        if (this.shortTermBuffer.length > shortTermBlocks) this.shortTermBuffer.shift();

        const mEnergy = this.calculateEnergy(this.momentaryBuffer);
        this.values.momentary = this.energyToLufs(mEnergy);
        
        const sEnergy = this.calculateEnergy(this.shortTermBuffer);
        this.values.shortTerm = this.energyToLufs(sEnergy);

        // Max Tracking
        if (this.values.momentary > this.values.momentaryMax) this.values.momentaryMax = this.values.momentary;
        if (this.values.shortTerm > this.values.shortTermMax) this.values.shortTermMax = this.values.shortTerm;

        // Integrated (Accumulation)
        if (this.momentaryBuffer.length > 0) {
            this.integratedBlocks.push(mEnergy);
            this.values.integrated = this.calculateIntegrated();
        }

        // --- True Peak ---
        const currentTpDb = 20 * Math.log10(maxPeak || 0.0000001);
        this.values.truePeak = currentTpDb;
        if (this.values.truePeak > this.values.truePeakMax) {
            this.values.truePeakMax = this.values.truePeak;
        }
    }

    getInterSamplePeak(data, i) {
        // Cubic Hermite Interpolation
        const y0 = data[i - 1];
        const y1 = data[i];
        const y2 = data[i + 1];
        const y3 = data[i + 2];

        const c0 = y1;
        const c1 = 0.5 * (y2 - y0);
        const c2 = y0 - 2.5 * y1 + 2.0 * y2 - 0.5 * y3;
        const c3 = 0.5 * (y3 - y0) + 1.5 * (y1 - y2);

        const a = 3 * c3;
        const b = 2 * c2;
        const c = c1;

        if (Math.abs(a) < 1e-7) return Math.abs(y1);

        const delta = b * b - 4 * a * c;
        if (delta < 0) return Math.abs(y1);

        const sqrtDelta = Math.sqrt(delta);
        const x1 = (-b + sqrtDelta) / (2 * a);
        const x2 = (-b - sqrtDelta) / (2 * a);

        let peak = 0;
        if (x1 >= 0 && x1 <= 1) {
            const val = ((c3 * x1 + c2) * x1 + c1) * x1 + c0;
            if (Math.abs(val) > peak) peak = Math.abs(val);
        }
        if (x2 >= 0 && x2 <= 1) {
            const val = ((c3 * x2 + c2) * x2 + c1) * x2 + c0;
            if (Math.abs(val) > peak) peak = Math.abs(val);
        }
        return Math.max(peak, Math.abs(y1));
    }

    calculateEnergy(buffer) {
        if (buffer.length === 0) return 0;
        let totalL = 0;
        let totalR = 0;
        for (let i = 0; i < buffer.length; i++) {
            totalL += buffer[i].l;
            totalR += buffer[i].r;
        }
        return (totalL / buffer.length) + (totalR / buffer.length);
    }

    energyToLufs(energy) {
        if (energy <= 0) return -100;
        const loudness = 10 * Math.log10(energy) - 0.691;
        return isFinite(loudness) ? loudness : -100;
    }

    calculateIntegrated() {
        if (this.integratedBlocks.length === 0) return -100;
        const absThresholdEnergy = 1.17235e-7; 
        
        let sumAbs = 0;
        let countAbs = 0;
        const passedAbs = [];

        for (let i = 0; i < this.integratedBlocks.length; i++) {
            const e = this.integratedBlocks[i];
            if (e > absThresholdEnergy) {
                passedAbs.push(e);
                sumAbs += e;
                countAbs++;
            }
        }
        if (countAbs === 0) return -100;

        const meanEnergyAbs = sumAbs / countAbs;
        const loudnessAbs = this.energyToLufs(meanEnergyAbs);
        const relThresholdDb = loudnessAbs - 10;
        const relThresholdEnergy = Math.pow(10, (relThresholdDb + 0.691) / 10);

        let sumFinal = 0;
        let countFinal = 0;
        for (let i = 0; i < passedAbs.length; i++) {
            const e = passedAbs[i];
            if (e > relThresholdEnergy) {
                sumFinal += e;
                countFinal++;
            }
        }
        if (countFinal === 0) return -100;
        
        return this.energyToLufs(sumFinal / countFinal);
    }
}

registerProcessor('loudness-processor', LoudnessProcessor);
`;

// --- 2. MAIN THREAD CLASS ---
export class LoudnessMeter {
    constructor(audioContext) {
        this.ctx = audioContext;
        this.input = this.ctx.createGain();
        this.output = this.ctx.createGain();
        
        // Mute output so we don't hear the analysis signal summing with the main audio
        this.output.gain.value = 0; 
        this.output.connect(this.ctx.destination);

        this.values = {
            momentary: -100,
            shortTerm: -100,
            momentaryMax: -100,
            shortTermMax: -100,
            truePeak: -100,
            truePeakMax: -100,
            integrated: -100
        };
        
        this.workletNode = null;
        this.init();
    }
    
    async init() {
        // --- A. FILTER CHAIN (ITU-R BS.1770-4) ---
        // Native nodes are extremely optimized, so we keep them in the main graph.
        
        this.shelfFilter = this.ctx.createBiquadFilter();
        this.shelfFilter.type = 'highshelf';
        this.shelfFilter.frequency.value = 1500;
        this.shelfFilter.gain.value = 4;
        this.shelfFilter.Q.value = 0.5;

        this.highPassFilter = this.ctx.createBiquadFilter();
        this.highPassFilter.type = 'highpass';
        this.highPassFilter.frequency.value = 38;
        this.highPassFilter.Q.value = 0.5;

        this.input.connect(this.shelfFilter);
        this.shelfFilter.connect(this.highPassFilter);
        
        // --- B. CHANNEL ROUTING ---
        // Pack 4 channels into the worklet: [FilteredL, FilteredR, RawL, RawR]
        this.merger = this.ctx.createChannelMerger(4);
        
        // Filtered Path -> Ch 0, 1
        this.highPassFilter.connect(this.merger, 0, 0);
        this.highPassFilter.connect(this.merger, 0, 1);
        
        // Raw Path -> Ch 2, 3
        this.splitter = this.ctx.createChannelSplitter(2);
        this.input.connect(this.splitter);
        this.splitter.connect(this.merger, 0, 2);
        this.splitter.connect(this.merger, 1, 3);
        
        // --- C. WORKLET LOADING ---
        try {
            const blob = new Blob([processorCode], { type: 'application/javascript' });
            const url = URL.createObjectURL(blob);
            
            await this.ctx.audioWorklet.addModule(url);
            
            this.workletNode = new AudioWorkletNode(this.ctx, 'loudness-processor', {
                numberOfInputs: 1,
                numberOfOutputs: 1,
                inputChannelCount: [4],
                outputChannelCount: [2]
            });
            
            this.merger.connect(this.workletNode);
            this.workletNode.connect(this.output); 
            
            this.workletNode.port.onmessage = (event) => {
                this.values = event.data;
            };

            // Cleanup
            URL.revokeObjectURL(url);
            
        } catch (e) {
            console.error("Failed to load Loudness Worklet:", e);
        }
    }

    reset() {
        // Reset UI values immediately
        this.values = {
            momentary: -100,
            shortTerm: -100,
            momentaryMax: -100,
            shortTermMax: -100,
            truePeak: -100,
            truePeakMax: -100,
            integrated: -100
        };

        // Tell Worklet to reset internal history (Integrated LUFS, buffers)
        if (this.workletNode) {
            this.workletNode.port.postMessage('reset');
        }
    }
}