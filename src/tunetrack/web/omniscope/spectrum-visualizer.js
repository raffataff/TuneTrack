import { DrawingUtils } from './drawing-utils.js';

export class SpectrumVisualizer {
    constructor(peakTracker, onThresholdChange) {
        this.peakTracker = peakTracker;
        this.onThresholdChange = onThresholdChange;
        this.dataArray = null;
        
        // M/S Arrays
        this.dataArrayMid = null;
        this.dataArraySide = null;
        
        // View State
        this.minFreq = 5;
        this.maxFreq = 24000;
        this.minDb = -100;
        this.maxDb = 0;
        this.isDragging = false;
        this.lastMouseX = 0;
        this.lastMouseY = 0;
        
        // Constants
        this.ABS_MIN_FREQ = 5;
        this.ABS_MAX_FREQ = 24000;

        // Interaction State
        this.draggingThreshold = null;
        this.hoverThreshold = null;
        this.lastThresholds = null;
    }

    resetView() {
        this.minFreq = 5;
        this.maxFreq = 24000;
        this.minDb = -100;
        this.maxDb = 0;
    }

    getFreqFromX(x, width) {
        const margin = 60;
        const plotWidth = width - margin * 2;
        if (plotWidth <= 0) return this.minFreq;
        const t = (x - margin) / plotWidth;
        return this.minFreq * Math.pow(this.maxFreq / this.minFreq, t);
    }

    getXFromFreq(freq, width) {
        const margin = 60;
        const plotWidth = width - margin * 2;
        const t = Math.log(freq / this.minFreq) / Math.log(this.maxFreq / this.minFreq);
        return margin + t * plotWidth;
    }

    // UPDATED: Clamped to prevent bleeding below graph
    getYFromDb(db, height) {
        const margin = 60;
        const plotHeight = height - margin * 2;
        const range = this.maxDb - this.minDb;
        
        // Clamp input to visual range
        const clampedDb = Math.max(this.minDb, Math.min(this.maxDb, db));
        
        const t = (clampedDb - this.minDb) / range;
        return margin + plotHeight - (t * plotHeight);
    }

    getDbFromY(y, height) {
        const margin = 60;
        const plotHeight = height - margin * 2;
        const range = this.maxDb - this.minDb;
        const t = (margin + plotHeight - y) / plotHeight;
        return this.minDb + t * range;
    }

    // --- ORIGINAL INTERACTION LOGIC RESTORED ---

    handleWheel(e) {
        e.preventDefault();
        const width = e.target.width / window.devicePixelRatio;
        const height = e.target.height / window.devicePixelRatio;
        const margin = 60;
        const rect = e.target.getBoundingClientRect();
        
        if (e.shiftKey) {
            // Amplitude Zoom (Y-Axis)
            const plotHeight = height - margin * 2;
            const y = e.clientY - rect.top;
            if (y < margin || y > height - margin) return;

            const t = (y - margin) / plotHeight;
            const mouseDb = this.maxDb - t * (this.maxDb - this.minDb);
            const zoomSpeed = 0.1;
            const delta = Math.sign(e.deltaY) * zoomSpeed;
            const currentRange = this.maxDb - this.minDb;
            let newRange = currentRange * (1 + delta);
            newRange = Math.max(10, Math.min(200, newRange)); // Clamp range
            
            let newMax = mouseDb + t * newRange;
            let newMin = newMax - newRange;
            
            // Constrain limits
            if (newMax > 20) { newMax = 20; newMin = newMax - newRange; }
            if (newMin < -160) { newMin = -160; newMax = newMin + newRange; }
            
            this.minDb = newMin; 
            this.maxDb = newMax;
        } else {
            // Frequency Zoom (X-Axis)
            const x = e.clientX - rect.left;
            if (x < margin || x > width - margin) return;
            const mouseFreq = this.getFreqFromX(x, width);
            const currentLogRange = Math.log(this.maxFreq / this.minFreq);
            const t = Math.log(mouseFreq / this.minFreq) / currentLogRange;
            const zoomSpeed = 0.1;
            const delta = Math.sign(e.deltaY) * zoomSpeed;
            let newLogRange = currentLogRange * (1 + delta);
            
            const maxLogRangeLeft = (Math.log(mouseFreq) - Math.log(this.ABS_MIN_FREQ)) / t;
            const maxLogRangeRight = (Math.log(this.ABS_MAX_FREQ) - Math.log(mouseFreq)) / (1 - t);
            newLogRange = Math.min(newLogRange, maxLogRangeLeft, maxLogRangeRight);
            
            const minLogRange = Math.log(2); 
            const maxLogRange = Math.log(this.ABS_MAX_FREQ / this.ABS_MIN_FREQ);
            newLogRange = Math.max(minLogRange, Math.min(maxLogRange, newLogRange));
            
            const logNewMin = Math.log(mouseFreq) - t * newLogRange;
            const logNewMax = logNewMin + newLogRange;
            this.minFreq = Math.exp(logNewMin);
            this.maxFreq = Math.exp(logNewMax);
        }
    }

    handleMouseDown(e) {
        const rect = e.target.getBoundingClientRect();
        // Unused x, y variables in original, but keeping structure
        // const x = e.clientX - rect.left;
        // const y = e.clientY - rect.top;
        
        if (this.hoverThreshold) { 
            this.draggingThreshold = this.hoverThreshold; 
            this.isDragging = false; 
        } else { 
            this.isDragging = true; 
        }
        this.lastMouseX = e.clientX; 
        this.lastMouseY = e.clientY;
    }

    handleMouseMove(e) {
        const rect = e.target.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const width = e.target.width / window.devicePixelRatio;
        const height = e.target.height / window.devicePixelRatio;

        // 1. Threshold Dragging
        if (this.draggingThreshold) {
            const db = this.getDbFromY(y, height);
            const clampedDb = Math.max(-60, Math.min(0, db));
            if (this.onThresholdChange) this.onThresholdChange(this.draggingThreshold, clampedDb);
            e.target.style.cursor = 'ns-resize';
            return;
        }

        // 2. Threshold Hover Detection
        if (!this.isDragging) {
            this.checkThresholdHover(x, y, width, height);
            e.target.style.cursor = this.hoverThreshold ? 'ns-resize' : 'default';
        }

        // 3. Panning
        if (!this.isDragging) return;
        
        const deltaX = e.clientX - this.lastMouseX;
        const deltaY = e.clientY - this.lastMouseY;
        this.lastMouseX = e.clientX; 
        this.lastMouseY = e.clientY;
        const margin = 60;
        
        // Pan Frequency
        if (deltaX !== 0) {
            const plotWidth = width - margin * 2;
            const dt = deltaX / plotWidth;
            const currentLogRange = Math.log(this.maxFreq / this.minFreq);
            const logShift = dt * currentLogRange;
            let logNewMin = Math.log(this.minFreq) - logShift;
            let logNewMax = Math.log(this.maxFreq) - logShift;
            
            // Bounds check
            if (logNewMin < Math.log(this.ABS_MIN_FREQ)) { 
                const diff = Math.log(this.ABS_MIN_FREQ) - logNewMin; 
                logNewMin += diff; 
                logNewMax += diff; 
            }
            if (logNewMax > Math.log(this.ABS_MAX_FREQ)) { 
                const diff = logNewMax - Math.log(this.ABS_MAX_FREQ); 
                logNewMin -= diff; 
                logNewMax -= diff; 
            }
            this.minFreq = Math.exp(logNewMin);
            this.maxFreq = Math.exp(logNewMax);
        }

        // Pan Amplitude
        if (deltaY !== 0) {
            const plotHeight = height - margin * 2;
            const currentRange = this.maxDb - this.minDb;
            const dbShift = (deltaY / plotHeight) * currentRange;
            let newMax = this.maxDb + dbShift;
            let newMin = this.minDb + dbShift;
            
            if (newMax > 20) { 
                const diff = newMax - 20; 
                newMax -= diff; 
                newMin -= diff; 
            }
            if (newMin < -160) { 
                const diff = -160 - newMin; 
                newMin += diff; 
                newMax += diff; 
            }
            this.maxDb = newMax;
            this.minDb = newMin;
        }
    }

    checkThresholdHover(x, y, width, height) {
        if (!this.lastThresholds) return;
        const freq = this.getFreqFromX(x, width);
        const bassMax = 250;
        const midMax = 4000;
        let targetThreshold = null;
        let targetType = null;
        
        if (freq >= this.minFreq && freq < bassMax) { targetThreshold = this.lastThresholds.bass; targetType = 'bass'; }
        else if (freq >= bassMax && freq < midMax) { targetThreshold = this.lastThresholds.mid; targetType = 'mid'; }
        else if (freq >= midMax && freq <= this.maxFreq) { targetThreshold = this.lastThresholds.high; targetType = 'high'; }
        
        if (targetType) {
            const lineY = this.getYFromDb(targetThreshold, height);
            if (Math.abs(y - lineY) < 10) { this.hoverThreshold = targetType; return; }
        }
        this.hoverThreshold = null;
    }

    handleMouseUp() {
        this.isDragging = false;
        this.draggingThreshold = null;
    }

    // --- DRAWING LOGIC ---

    draw(ctx, analyzer, width, height, thresholds, style = 'bars', slope = 0, isolationBand = null, mousePos = null, colors = null, analyzerMid = null, analyzerSide = null) {
        this.lastThresholds = thresholds;
        const bufferLength = analyzer.frequencyBinCount;
        
        if (!this.dataArray || this.dataArray.length !== bufferLength) {
            this.dataArray = new Float32Array(bufferLength);
            this.dataArrayMid = new Float32Array(bufferLength);
            this.dataArraySide = new Float32Array(bufferLength);
        }
        
        analyzer.getFloatFrequencyData(this.dataArray);
        
        // Fetch M/S Data if needed
        if (style === 'midside' && analyzerMid && analyzerSide) {
            analyzerMid.getFloatFrequencyData(this.dataArrayMid);
            analyzerSide.getFloatFrequencyData(this.dataArraySide);
        }

        const sampleRate = analyzer.context.sampleRate;
        const nyquist = sampleRate / 2;

        DrawingUtils.drawGrid(ctx, width, height);
        DrawingUtils.drawFrequencyLabels(ctx, width, height, this.minFreq, this.maxFreq);
        DrawingUtils.drawAmplitudeLabels(ctx, width, height, this.minDb, this.maxDb);

        const margin = 60;
        const plotWidth = width - margin * 2;
        const plotHeight = height - margin * 2;
        const numBars = Math.floor(plotWidth); 
        
        const bassMax = 250;
        const midMax = 4000;
        const currentPeaks = [];
        const dataPoints = [];
        
        // Arrays for M/S points
        const midPoints = [];
        const sidePoints = [];

        const dbMin = this.minDb;
        const dbRange = this.maxDb - dbMin;
        const logMin = Math.log(this.minFreq);
        const logMax = Math.log(this.maxFreq);
        const logRange = logMax - logMin;

        for (let i = 0; i < numBars; i++) {
            const tStart = i / numBars;
            const tEnd = (i + 1) / numBars;
            const freqStart = Math.exp(logMin + tStart * logRange);
            const freqEnd = Math.exp(logMin + tEnd * logRange);

            let binStart = Math.floor((freqStart / nyquist) * bufferLength);
            let binEnd = Math.floor((freqEnd / nyquist) * bufferLength);
            if (binStart < 0) binStart = 0;
            if (binEnd >= bufferLength) binEnd = bufferLength - 1;
            if (binEnd < binStart) binEnd = binStart;

            // Helper to get Max dB in current bin range
            const getMaxDb = (arr) => {
                let max = -1000;
                for (let b = binStart; b <= binEnd; b++) {
                    const val = arr[b];
                    if (val > max) max = val;
                }
                return max === -1000 ? -140 : max;
            };

            const centerFreq = (freqStart + freqEnd) / 2;

            // Apply Slope
            const processDb = (rawDb) => {
                let db = rawDb;
                if (slope !== 0) {
                    const octaves = Math.log2(centerFreq / 1000);
                    db += (slope * octaves);
                }
                return isFinite(db) ? db : -140;
            };

            // 1. Calculate Standard (Main) Data
            let maxDbInBin = getMaxDb(this.dataArray);
            let displayDb = processDb(maxDbInBin);

            let visualPercent = (displayDb - dbMin) / dbRange;
            if (visualPercent < 0) visualPercent = 0;
            if (visualPercent > 1) visualPercent = 1;

            const barHeight = visualPercent * plotHeight;
            const x = margin + i;
            const y = margin + plotHeight - barHeight;

            // Threshold Logic
            let threshold;
            if (centerFreq <= bassMax) threshold = thresholds.bass;
            else if (centerFreq <= midMax) threshold = thresholds.mid;
            else threshold = thresholds.high;

            if (displayDb > threshold) {
                currentPeaks.push({freq: centerFreq, x, db: displayDb});
            }

            // 2. Prepare Data for Drawing
            if (style !== 'midside') {
                // Color Logic
                let activeThreshold = (centerFreq <= bassMax) ? thresholds.bass : (centerFreq <= midMax ? thresholds.mid : thresholds.high);
                const colorMax = activeThreshold;
                const colorMin = activeThreshold - 40; 

                let intensity = (displayDb - colorMin) / (colorMax - colorMin);
                intensity = Math.max(0, Math.min(1, intensity));

                let color;
                if (colors && colors.lowAmp && colors.midAmp && colors.highAmp) {
                    color = this.interpolateThreeColors(colors.lowAmp, colors.midAmp, colors.highAmp, intensity);
                } else {
                    const hue = 220 - (intensity * 220);
                    const lightness = 50 + (intensity * 10);
                    color = `hsl(${hue}, 100%, ${lightness}%)`;
                }
                
                dataPoints.push({
                    x, y, barHeight, barWidth: 1.2, color, percent: visualPercent, freq: centerFreq, db: displayDb
                });
            } else {
                // 3. Prepare M/S Data
                const maxDbMid = getMaxDb(this.dataArrayMid);
                const valMid = processDb(maxDbMid);
                const yMid = this.getYFromDb(valMid, height);

                const maxDbSide = getMaxDb(this.dataArraySide);
                const valSide = processDb(maxDbSide);
                const ySide = this.getYFromDb(valSide, height);

                midPoints.push({ x, y: yMid });
                sidePoints.push({ x, y: ySide });
            }
        }
        
        switch(style) {
            case 'bars': this.drawBars(ctx, dataPoints); break;
            case 'line': this.drawLine(ctx, dataPoints, margin, plotHeight); break;
            case 'filled': this.drawFilled(ctx, dataPoints, margin, plotHeight); break;
            case 'dots': this.drawDots(ctx, dataPoints); break;
            case 'midside': this.drawMidSide(ctx, midPoints, sidePoints, margin, plotHeight, colors); break;
        }

        this.peakTracker.updatePeaks(currentPeaks);
        this.drawPeakDots(ctx, margin, width);
        if (isolationBand) this.drawIsolationBand(ctx, isolationBand, margin, height, colors);
        if (mousePos) this.drawTooltip(ctx, mousePos, dataPoints, width, height, margin);
        this.drawThresholds(ctx, width, height, thresholds, colors);
        this.drawPeakInfo(thresholds);
    }
    
    // UPDATED M/S DRAWER (With Clipping)
    drawMidSide(ctx, midPoints, sidePoints, margin, plotHeight, colors) {
        if (midPoints.length === 0) return;

        const midColor = colors?.midChan || '#00ff88';
        const sideColor = colors?.sideChan || '#ffaa00';

        // 1. Define the Graph Area Boundaries
        const graphBottom = margin + plotHeight;
        const graphWidth = ctx.canvas.width / window.devicePixelRatio - (margin * 2);

        // 2. Apply Clipping Mask
        ctx.save();
        ctx.beginPath();
        ctx.rect(margin, margin, graphWidth, plotHeight);
        ctx.clip();

        // --- DRAW SIDE (Background) ---
        ctx.strokeStyle = sideColor;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        
        // Anchor to bottom-left
        ctx.moveTo(sidePoints[0].x, graphBottom);
        
        sidePoints.forEach((pt) => {
            ctx.lineTo(pt.x, pt.y);
        });
        
        // Anchor to bottom-right
        ctx.lineTo(sidePoints[sidePoints.length - 1].x, graphBottom);
        
        ctx.stroke();
        ctx.fillStyle = this.hexToRgba(sideColor, 0.15); 
        ctx.fill();

        // --- DRAW MID (Foreground) ---
        ctx.strokeStyle = midColor;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        
        // Anchor to bottom-left
        ctx.moveTo(midPoints[0].x, graphBottom);
        
        midPoints.forEach((pt) => {
            ctx.lineTo(pt.x, pt.y);
        });
        
        // Anchor to bottom-right
        ctx.lineTo(midPoints[midPoints.length - 1].x, graphBottom);
        
        ctx.stroke();
        ctx.fillStyle = this.hexToRgba(midColor, 0.1);
        ctx.fill();
        
        // 3. Remove Clipping Mask
        ctx.restore();
        
        // Legend
        ctx.font = '10px Space Mono';
        ctx.textAlign = 'left';
        ctx.fillStyle = midColor; ctx.fillText('MID', margin + 10, margin + 20);
        ctx.fillStyle = sideColor; ctx.fillText('SIDE', margin + 40, margin + 20);
    }

    hexToRgba(hex, alpha) {
        const r = parseInt(hex.substring(1, 3), 16);
        const g = parseInt(hex.substring(3, 5), 16);
        const b = parseInt(hex.substring(5, 7), 16);
        return `rgba(${r}, ${g}, ${b}, ${alpha})`;
    }
    
    interpolateThreeColors(c1, c2, c3, t) {
        let resultColor;
        
        if (t < 0.5) {
            // First Half
            const localT = t * 2; 
            resultColor = this.mixColors(c1, c2, localT);
        } else {
            // Second Half
            const localT = (t - 0.5) * 2;
            resultColor = this.mixColors(c2, c3, localT);
        }

        // Bloom
        if (t > 0.8) {
            const bloom = (t - 0.8) * 5.0; 
            resultColor = this.mixRgbWithWhite(resultColor, bloom);
        }
        
        return `rgb(${resultColor.r}, ${resultColor.g}, ${resultColor.b})`;
    }

    mixColors(hex1, hex2, t) {
        const h1 = hex1.replace('#', '');
        const h2 = hex2.replace('#', '');
        
        const r1 = parseInt(h1.substring(0, 2), 16);
        const g1 = parseInt(h1.substring(2, 4), 16);
        const b1 = parseInt(h1.substring(4, 6), 16);
        
        const r2 = parseInt(h2.substring(0, 2), 16);
        const g2 = parseInt(h2.substring(2, 4), 16);
        const b2 = parseInt(h2.substring(4, 6), 16);
        
        return {
            r: Math.round(r1 + (r2 - r1) * t),
            g: Math.round(g1 + (g2 - g1) * t),
            b: Math.round(b1 + (b2 - b1) * t)
        };
    }

    mixRgbWithWhite(rgb, t) {
        return {
            r: Math.round(rgb.r + (255 - rgb.r) * t),
            g: Math.round(rgb.g + (255 - rgb.g) * t),
            b: Math.round(rgb.b + (255 - rgb.b) * t)
        };
    }

    drawThresholds(ctx, width, height, thresholds, colors) {
        const margin = 60;
        const bassMax = 250;
        const midMax = 4000;
        const bassX = this.getXFromFreq(bassMax, width);
        const midX = this.getXFromFreq(midMax, width);
        const endX = width - margin;
        const drawLine = (y, x1, x2, color) => {
            if (y >= margin && y <= height - margin) {
                ctx.strokeStyle = color;
                ctx.setLineDash([4, 4]);
                ctx.lineWidth = 2;
                ctx.beginPath();
                ctx.moveTo(x1, y);
                ctx.lineTo(x2, y);
                ctx.stroke();
            }
        };
        const startX = Math.max(margin, this.getXFromFreq(this.minFreq, width));
        const limitX = Math.min(endX, this.getXFromFreq(this.maxFreq, width));

        const bassColor = colors?.thresholdBass || '#00ff88';
        const midColor = colors?.thresholdMid || '#00aaff';
        const highColor = colors?.thresholdHigh || '#ff00aa';

        if (startX < bassX) drawLine(this.getYFromDb(thresholds.bass, height), startX, Math.min(bassX, limitX), bassColor);
        if (bassX < midX && bassX < limitX) drawLine(this.getYFromDb(thresholds.mid, height), Math.max(startX, bassX), Math.min(midX, limitX), midColor);
        if (midX < limitX) drawLine(this.getYFromDb(thresholds.high, height), Math.max(startX, midX), limitX, highColor);
        ctx.setLineDash([]);
    }
    
    drawPeakDots(ctx, margin, width) {
        const dots = this.peakTracker.peakDots;
        dots.forEach(dot => {
            const x = this.getXFromFreq(dot.freq, width);
            if (x < margin || x > width - margin) return;
            const count = dot.count;
            let color;
            if (count <= 5) color = '#00ff00';
            else if (count <= 30) { const t = (count - 5) / 10; const r = Math.floor(255 * t); color = `rgb(${r}, 255, 0)`; }
            else if (count <= 60) { const t = (count - 15) / 15; const g = Math.floor(255 * (1 - t)); color = `rgb(255, ${g}, 0)`; }
            else color = '#ff0000';
            const dotsToShow = Math.min(count, 10);
            for (let i = 0; i < dotsToShow; i++) {
                ctx.fillStyle = color.replace('rgb', 'rgba').replace(')', `, 0.7)`);
                ctx.beginPath();
                ctx.arc(x, margin - 10 - i * 4, 3, 0, Math.PI * 2);
                ctx.fill();
            }
        });
    }
    
    drawBars(ctx, dataPoints) {
        dataPoints.forEach(point => {
            ctx.fillStyle = point.color;
            ctx.fillRect(point.x, point.y, point.barWidth, point.barHeight);
        });
    }
    
    drawLine(ctx, dataPoints, margin, plotHeight) {
        if (dataPoints.length === 0) return;
        ctx.strokeStyle = '#00ff88';
        ctx.lineWidth = 2;
        ctx.beginPath();
        dataPoints.forEach((point, i) => {
            const centerX = point.x + point.barWidth / 2;
            if (i === 0) ctx.moveTo(centerX, point.y);
            else ctx.lineTo(centerX, point.y);
        });
        ctx.stroke();
    }
    
    drawFilled(ctx, dataPoints, margin, plotHeight) {
        if (dataPoints.length === 0) return;
        const gradient = ctx.createLinearGradient(0, margin, 0, margin + plotHeight);
        gradient.addColorStop(0, 'rgba(0, 255, 136, 0.8)');
        gradient.addColorStop(0.5, 'rgba(0, 170, 255, 0.6)');
        gradient.addColorStop(1, 'rgba(0, 170, 255, 0.2)');
        ctx.fillStyle = gradient;
        ctx.beginPath();
        const firstPoint = dataPoints[0];
        ctx.moveTo(firstPoint.x, margin + plotHeight);
        ctx.lineTo(firstPoint.x, firstPoint.y);
        dataPoints.forEach(point => {
            const centerX = point.x + point.barWidth / 2;
            ctx.lineTo(centerX, point.y);
        });
        const lastPoint = dataPoints[dataPoints.length - 1];
        ctx.lineTo(lastPoint.x + lastPoint.barWidth, lastPoint.y);
        ctx.lineTo(lastPoint.x + lastPoint.barWidth, margin + plotHeight);
        ctx.closePath();
        ctx.fill();
    }
    
    drawDots(ctx, dataPoints) {
        dataPoints.forEach(point => {
            ctx.fillStyle = point.color;
            const centerX = point.x + point.barWidth / 2;
            const radius = 2 + point.percent * 4;
            ctx.beginPath();
            ctx.arc(centerX, point.y, radius, 0, Math.PI * 2);
            ctx.fill();
        });
    }
    
    drawIsolationBand(ctx, isolationBand, margin, height, colors) {
        const lowX = isolationBand.freqToX(isolationBand.lowCutoff);
        const highX = isolationBand.freqToX(isolationBand.highCutoff);
        const plotWidth = ctx.canvas.width / window.devicePixelRatio - margin * 2;
        if (highX < margin || lowX > margin + plotWidth) return;
        const bandColor = colors?.thresholdBass || '#00ff88';
        const hexToRgba = (hex, alpha) => {
            const r = parseInt(hex.substring(1, 3), 16);
            const g = parseInt(hex.substring(3, 5), 16);
            const b = parseInt(hex.substring(5, 7), 16);
            return `rgba(${r}, ${g}, ${b}, ${alpha})`;
        };
        const rgba = hexToRgba(bandColor, 0.1);
        ctx.fillStyle = rgba;
        const rx = Math.max(margin, lowX);
        const rw = Math.min(margin + plotWidth, highX) - rx;
        if (rw > 0) ctx.fillRect(rx, margin, rw, height - margin * 2);
        
        if (lowX >= margin && lowX <= margin + plotWidth) {
            ctx.strokeStyle = bandColor; ctx.lineWidth = 2; ctx.setLineDash([5, 5]);
            ctx.beginPath(); ctx.moveTo(lowX, margin); ctx.lineTo(lowX, height - margin); ctx.stroke();
            const handleY = height - margin / 2; const handleSize = 8;
            ctx.fillStyle = bandColor; ctx.fillRect(lowX - handleSize / 2, handleY - handleSize / 2, handleSize, handleSize);
            ctx.strokeRect(lowX - handleSize / 2, handleY - handleSize / 2, handleSize, handleSize);
            ctx.font = 'bold 11px Space Mono'; ctx.textAlign = 'center';
            const lowLabel = isolationBand.lowCutoff >= 1000 ? `${(isolationBand.lowCutoff / 1000).toFixed(1)}k` : `${Math.round(isolationBand.lowCutoff)}`;
            ctx.fillText(lowLabel, lowX, handleY - 15);
        }
        if (highX >= margin && highX <= margin + plotWidth) {
            ctx.beginPath(); ctx.moveTo(highX, margin); ctx.lineTo(highX, height - margin); ctx.stroke(); ctx.setLineDash([]);
            const handleY = height - margin / 2; const handleSize = 8;
            ctx.fillStyle = bandColor; ctx.fillRect(highX - handleSize / 2, handleY - handleSize / 2, handleSize, handleSize);
            ctx.strokeStyle = '#0a0a0a'; ctx.strokeRect(highX - handleSize / 2, handleY - handleSize / 2, handleSize, handleSize);
            ctx.font = 'bold 11px Space Mono'; ctx.textAlign = 'center';
            const highLabel = isolationBand.highCutoff >= 1000 ? `${(isolationBand.highCutoff / 1000).toFixed(1)}k` : `${Math.round(isolationBand.highCutoff)}`;
            ctx.fillText(highLabel, highX, handleY - 15);
        }
        ctx.setLineDash([]);
    }

    drawTooltip(ctx, mousePos, dataPoints, width, height, margin) {
        let hoverData = null;
        let isDot = false;
        
        const dots = this.peakTracker.peakDots;
        if (mousePos.y < margin + 10) {
            let bestDist = 20;
            dots.forEach(dot => {
                const x = this.getXFromFreq(dot.freq, width);
                const dx = Math.abs(mousePos.x - x);
                if (dx < bestDist) { bestDist = dx; hoverData = { ...dot, x: x }; isDot = true; }
            });
        }
        if (!hoverData && mousePos.y >= margin && mousePos.y <= height - margin) {
            let bestDist = 100;
            dataPoints.forEach(point => {
                const centerX = point.x + point.barWidth / 2;
                const dx = Math.abs(mousePos.x - centerX);
                if (dx < point.barWidth && dx < bestDist) { bestDist = dx; hoverData = point; isDot = false; }
            });
        }
        if (hoverData) {
            const freq = hoverData.freq;
            const freqLabel = freq >= 1000 ? `${(freq / 1000).toFixed(2)}k Hz` : `${Math.round(freq)} Hz`;
            let label2 = isDot ? `Peak Count: ${hoverData.count}` : `${hoverData.db.toFixed(1)} dB`;
            const x = isDot ? hoverData.x : hoverData.x + hoverData.barWidth / 2;
            const y = mousePos.y;
            
            ctx.strokeStyle = 'rgba(255, 255, 255, 0.3)'; ctx.setLineDash([2, 2]); ctx.lineWidth = 1;
            ctx.beginPath(); ctx.moveTo(x, margin); ctx.lineTo(x, height - margin); ctx.stroke(); ctx.setLineDash([]);
            
            ctx.font = '11px Space Mono';
            const w1 = ctx.measureText(freqLabel).width; const w2 = ctx.measureText(label2).width;
            const boxW = Math.max(w1, w2) + 20; const boxH = 40;
            let bx = mousePos.x + 15; let by = mousePos.y - 20;
            if (bx + boxW > width - 10) bx = mousePos.x - boxW - 15;
            if (by < 10) by = mousePos.y + 20;
            if (by + boxH > height) by = height - boxH - 10;
            
            ctx.fillStyle = 'rgba(15, 15, 15, 0.95)'; ctx.strokeStyle = '#444'; ctx.lineWidth = 1;
            ctx.beginPath(); ctx.rect(bx, by, boxW, boxH); ctx.fill(); ctx.stroke();
            ctx.textAlign = 'left'; ctx.fillStyle = '#00ff88'; ctx.fillText(freqLabel, bx + 10, by + 16);
            ctx.fillStyle = '#aaa'; ctx.fillText(label2, bx + 10, by + 30);
            
            if (!isDot) { ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(x, hoverData.y, 3, 0, Math.PI * 2); ctx.fill(); }
        }
    }

    drawPeakInfo(thresholds) {
        const infoContent = document.querySelector('.info-content');
        if (!infoContent) return;
        const sortedPeaks = this.peakTracker.getTopPeaks(10);
        let peakList = 'None';
        if (sortedPeaks.length > 0) {
            peakList = sortedPeaks.map(p => {
                const count = p.count;
                let colorDot;
                if (count <= 5) colorDot = '🟢';
                else if (count <= 15) colorDot = '🟡';
                else colorDot = '🔴';
                const freqLabel = p.freq >= 1000 ? `${(p.freq / 1000).toFixed(1)}k Hz` : `${Math.round(p.freq)} Hz`;
                return `${colorDot} ${freqLabel} (${count}x)`;
            }).join('<br>');
        }
        infoContent.innerHTML = `
        <div style="font-size: 0.8rem; line-height: 1.5;">
            <strong>Thresholds:</strong><br>
            Bass (20-250Hz): ${thresholds.bass.toFixed(1)} dB<br>
            Mid (250Hz-4kHz): ${thresholds.mid.toFixed(1)} dB<br>
            High (4-20kHz): ${thresholds.high.toFixed(1)} dB<br>
            <br>
            <strong>Peak Frequencies:</strong><br>
            <span style="font-size: 0.75rem; color: #999;">(🟢 1-5  🟡 6-15  🔴 16+)</span><br>
            ${peakList}
        </div>
    `;
    }
}